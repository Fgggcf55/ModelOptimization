import json
import os
import shutil
import sys
import tempfile
import codecs
import threading
import time
import uuid
from pathlib import Path
import re
from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFileDialog, QListWidget, QComboBox,
    QDoubleSpinBox, QLineEdit, QProgressBar, QCheckBox, QSlider,
    QScrollArea, QFrame, QStackedWidget, QAbstractSpinBox, QSizePolicy)
from .part_tree import PartTree
from .staged import DEFAULT, available_output, existing_project
from .surface_settings import slider_angle
from .preview import Preview
from .workspace_ui import (STYLE, PRODUCT_NAME, apply_theme, dark_palette, product_icon,
                           label, button, rule, Segments, BrandMark, EmptyView)
from . import __version__

POLYGON_MODES = (
    ('全三角面', 'triangles'),
    ('四边面和三角面', 'quads_triangles'),
    ('允许多边面', 'ngons'),
)


def _session_log_path():
    base = os.environ.get('LOCALAPPDATA') or str(Path.home())
    try:
        folder = Path(base) / 'ForgeBridge'
        folder.mkdir(parents=True, exist_ok=True)
        return folder / 'session.log'
    except OSError:
        return None


class SessionLog:
    """In-memory trace with a file copy; the window no longer shows a log panel."""

    def __init__(self, limit=2000):
        self.lines = []
        self.limit = limit
        self.path = _session_log_path()

    def appendPlainText(self, text):
        text = str(text)
        self.lines.append(text)
        if len(self.lines) > self.limit:
            del self.lines[:len(self.lines) - self.limit]
        if self.path is None:
            return
        try:
            if self.path.exists() and self.path.stat().st_size > 1_000_000:
                self.path.unlink()
            with self.path.open('a', encoding='utf-8') as stream:
                stream.write(text + '\n')
        except OSError:
            self.path = None

    def toPlainText(self):
        return '\n'.join(self.lines)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        apply_theme()
        self.setWindowTitle(f'{PRODUCT_NAME} {__version__} · 工业模型转换')
        self.resize(1220, 780)
        self.setMinimumSize(850, 590)
        self.setAcceptDrops(True)
        self.setWindowIcon(product_icon())
        self.proc=None; self.items=[]; self.todo=[]; self.current=None; self.partial=''
        self.cancelled=False; self.last_result=None; self.stage=''
        self.step_names=('打开模型','部件处理')
        self.cad_view=None
        from .cad_workspace import home
        self.cad_drafts=home()/'drafts'/uuid.uuid4().hex
        self.pending_imports=[]; self.queue_action='load'; self.resuming=False; self.resumed_record=None
        self.import_timer=QTimer(self); self.import_timer.setSingleShot(True)
        self.import_timer.timeout.connect(self._begin_import)
        self.documents={};self.preview_key=None;self.is_busy=False;self.action=None
        self.draft_touched=False;self.updating_controls=False;self.previous_selection=set()
        self.undo_stack=[]
        self.started_at=0; self.successes=0; self.failures=0
        self.session=Path(tempfile.mkdtemp(prefix='forgebridge-preview-'))
        self.dest=None;self.displayed=None;self.outputs={};self.view_error=None
        self.isolated_nodes=set()
        self.hide_converted=False
        root=QWidget();root.setObjectName('shell');self.setCentralWidget(root)
        layout=QVBoxLayout(root);layout.setContentsMargins(21,15,21,12);layout.setSpacing(12)
        header=QHBoxLayout();header.setSpacing(10)
        header.addWidget(BrandMark());header.addWidget(label(PRODUCT_NAME,'brand'))
        header.addStretch();layout.addLayout(header)
        body=QHBoxLayout();body.setSpacing(14);layout.addLayout(body,1)
        self._build_controls(body);self._build_view(body)
        self._install_shortcuts()
        self.log=SessionLog()
        foot=QHBoxLayout();self.status=label('等待选择模型','muted');self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        foot.addWidget(self.status,1);self.progress=QProgressBar();self.progress.setTextVisible(False)
        self.progress.setFixedWidth(130);self.progress.setValue(0);foot.addWidget(self.progress);layout.addLayout(foot)
        self.clock=QTimer(self);self.clock.timeout.connect(self.tick);self.clock.start(500)
        self.base_format_changed();self.format_changed();self.update_retain_note();self._sync_input()

    def _build_controls(self, body):
        side=QFrame();side.setObjectName('card');side.setFixedWidth(360);body.addWidget(side)
        outer=QVBoxLayout(side);outer.setContentsMargins(14,12,14,12);outer.setSpacing(8)
        self.steps=Segments(self.step_names)
        self.steps.setAccessibleName('工作步骤');outer.addWidget(self.steps)
        self.pages=QStackedWidget();outer.addWidget(self.pages,1)
        self.steps.currentTextChanged.connect(lambda _:self.pages.setCurrentIndex(0 if self.steps.currentText()==self.step_names[0] else 1))
        self.steps.choices[self.step_names[1]].setEnabled(False)
        first=QWidget();self.pages.addWidget(first)
        layout=QVBoxLayout(first);layout.setContentsMargins(0,0,0,0);layout.setSpacing(8)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);layout.addWidget(scroll,1)
        inner=QWidget();inner.setObjectName('scrollBody');scroll.setWidget(inner)
        col=QVBoxLayout(inner);col.setContentsMargins(1,4,4,0);col.setSpacing(9)
        self.add_btn=button('打开 STEP / STP…',self.choose,'inputButton');col.addWidget(self.add_btn)
        row=QHBoxLayout();self.input_note=label('','muted');row.addWidget(self.input_note,1)
        self.list_btn=button('文件列表',lambda:self.file_panel.setVisible(self.list_btn.isChecked()),'textButton')
        self.list_btn.setCheckable(True);row.addWidget(self.list_btn);col.addLayout(row)
        self.file_panel=QWidget();listing=QVBoxLayout(self.file_panel);listing.setContentsMargins(0,0,0,0)
        self.queue=QListWidget();self.queue.setMaximumHeight(100);listing.addWidget(self.queue)
        self.queue.itemDoubleClicked.connect(self._reopen_result)
        self.clear_btn=button('清空列表',self.clear,'textButton');listing.addWidget(self.clear_btn,0,Qt.AlignRight)
        col.addWidget(self.file_panel);self.file_panel.hide()
        col.addWidget(rule());col.addWidget(label('基础模型格式','field'))
        self.base_format=Segments(['GLB','FBX']);self.base_format.setAccessibleName('第一步基础格式');col.addWidget(self.base_format)
        col.addWidget(label('保存位置','field'))
        row=QHBoxLayout();self.folder=QLineEdit();self.folder.setPlaceholderText('与源文件同一目录');self.folder.setAccessibleName('输出文件夹')
        self.browse=button('浏览…',self.choose_folder);row.addWidget(self.folder,1);row.addWidget(self.browse);col.addLayout(row)
        self.advanced_btn=button('更多转换选项',lambda:self.advanced.setVisible(self.advanced_btn.isChecked()),'textButton')
        self.advanced_btn.setCheckable(True);col.addWidget(self.advanced_btn,0,Qt.AlignLeft)
        self.advanced=QWidget();adv=QVBoxLayout(self.advanced);adv.setContentsMargins(0,1,0,3)
        adv.addWidget(label('打开模型时的向上轴','field'));self.up=QComboBox();self.up.addItems(['Z 向上','Y 向上']);adv.addWidget(self.up)
        self.fbx_blender=QCheckBox('基础 FBX 使用 Blender 兼容变换');adv.addWidget(self.fbx_blender)
        self.base_format.currentTextChanged.connect(self.base_format_changed)
        col.addWidget(self.advanced);self.advanced.hide();col.addStretch()
        self.start_btn=button('保存基础模型',self.start);layout.addWidget(self.start_btn)
        self.start_btn.setToolTip('将列表中的完整基础网格和工作记录保存到指定目录。')
        self.open_record_btn=button('打开已有工作记录…',self.open_record,'textButton');layout.addWidget(self.open_record_btn)

        edit_scroll=QScrollArea();edit_scroll.setWidgetResizable(True);edit_scroll.setFrameShape(QFrame.NoFrame)
        edit_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.pages.addWidget(edit_scroll)
        edit=QWidget();edit.setObjectName('scrollBody');edit_scroll.setWidget(edit)
        edit_col=QVBoxLayout(edit);edit_col.setContentsMargins(0,1,0,0);edit_col.setSpacing(5)
        self.doc_combo=QComboBox();self.doc_combo.setAccessibleName('当前装配');edit_col.addWidget(self.doc_combo)
        self.doc_combo.currentIndexChanged.connect(self._switch_doc);self.doc_combo.hide()
        row=QHBoxLayout();row.addWidget(label('装配场景树','section'));row.addStretch()
        self.select_all_btn=button('全选',lambda:self.tree.set_checked(self.tree.rows),'textButton')
        self.clear_sel_btn=button('清空',lambda:self.tree.set_checked([]),'textButton')
        self.sort_btn=button('按面数',self._toggle_sort,'toggleChip')
        self.sort_btn.setCheckable(True)
        self.sort_btn.setToolTip('按面数排序：已转换的部件在前，未转换的在后，各自按面数从多到少')
        self.search_btn=button('搜索',self._toggle_search,'toggleChip');self.search_btn.setCheckable(True)
        self.search_btn.setToolTip('选中后按名称过滤场景树，取消选中恢复完整列表')
        row.addWidget(self.select_all_btn);row.addWidget(self.clear_sel_btn)
        row.addWidget(self.sort_btn);row.addWidget(self.search_btn)
        edit_col.addLayout(row)
        self.search_row=QWidget();find=QHBoxLayout(self.search_row);find.setContentsMargins(0,0,0,0);find.setSpacing(6)
        self.search_edit=QLineEdit();self.search_edit.setPlaceholderText('搜索部件名…')
        self.search_edit.setClearButtonEnabled(True);self.search_edit.setAccessibleName('搜索部件')
        self.search_edit.textChanged.connect(self._search_changed)
        find.addWidget(self.search_edit,1)
        edit_col.addWidget(self.search_row);self.search_row.hide()
        self.tree=PartTree();self.tree.setMinimumHeight(90);edit_col.addWidget(self.tree,1)
        self.tree.checkedChanged.connect(self.selected)
        self.selection_note=label('勾选要一起处理的部件','muted',True);edit_col.addWidget(self.selection_note)
        row=QHBoxLayout();row.addWidget(label('面数保留比例','field'));row.addStretch()
        self.retain_ratio=QDoubleSpinBox();self.retain_ratio.setObjectName('ratio');self.retain_ratio.setDecimals(2)
        self.retain_ratio.setRange(.01,1.);self.retain_ratio.setSingleStep(.01);self.retain_ratio.setValue(1.)
        self.retain_ratio.setAccessibleName('面数保留比例');self.retain_ratio.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.retain_ratio.setFixedWidth(64);self.retain_ratio.setAlignment(Qt.AlignCenter)
        self.retain_ratio.setToolTip('1.00 保留基础网格。小零件和边界会影响实际保留面数。')
        row.addWidget(self.retain_ratio);edit_col.addLayout(row)
        self.rate_slider=QSlider(Qt.Horizontal);self.rate_slider.setAccessibleName('目标保留百分比')
        self.rate_slider.setRange(1,100);self.rate_slider.setValue(100);self.rate_slider.setPageStep(5)
        edit_col.addWidget(self.rate_slider);self.retain_note=label('','muted',True);self.retain_note.hide()
        self.rate_slider.valueChanged.connect(lambda value:self.retain_ratio.setValue(value/100))
        self.retain_ratio.valueChanged.connect(self._draft_edited)
        self.retain_ratio.valueChanged.connect(self.update_retain_note)
        row=QHBoxLayout();self.face_label=label('布线方式','field');row.addWidget(self.face_label)
        self.polygon_mode=QComboBox();self.polygon_mode.setAccessibleName('所选部件的布线方式')
        for title,value in POLYGON_MODES:self.polygon_mode.addItem(title,value)
        row.addWidget(self.polygon_mode,1);edit_col.addLayout(row)
        self.polygon_note=label('','muted',True);edit_col.addWidget(self.polygon_note)
        self.polygon_mode.currentIndexChanged.connect(self.update_polygon_note)
        self.polygon_mode.currentIndexChanged.connect(self._draft_edited)
        row=QHBoxLayout();self.apply_btn=button('转换所选部件',self.apply_selection,'primary')
        self.restore_btn=button('恢复原样',lambda:self.apply_selection(reset=True))
        self.restore_btn.setToolTip('将勾选部件恢复为基础网格和三角面');row.addWidget(self.apply_btn,1);row.addWidget(self.restore_btn)
        edit_col.addLayout(row);edit_col.addWidget(rule())
        row=QHBoxLayout();row.addWidget(label('整套导出','field'))
        self.format=Segments(['GLB','FBX']);self.format.setAccessibleName('第二步最终格式')
        row.addWidget(self.format,1);edit_col.addLayout(row)
        self.export_blender=QCheckBox('最终 FBX 使用 Blender 兼容变换');edit_col.addWidget(self.export_blender)
        self.format.currentTextChanged.connect(self.format_changed)
        self.export_btn=button('导出整套装配',self.export_assembly);edit_col.addWidget(self.export_btn)
        self.cancel_btn=button('取消任务',self.cancel);self.cancel_btn.hide();self.cancel_btn.setEnabled(False);outer.addWidget(self.cancel_btn)

    def _build_view(self, body):
        right=QWidget();body.addWidget(right,1);column=QVBoxLayout(right)
        column.setContentsMargins(0,0,0,0);column.setSpacing(10)
        frame=QFrame();frame.setObjectName('card');column.addWidget(frame,1)
        box=QVBoxLayout(frame);box.setContentsMargins(11,10,11,10);box.setSpacing(8)
        bar=QHBoxLayout();self.preview_title=label('三维预览','section');bar.addWidget(self.preview_title);bar.addStretch()
        legend=label('<span style="color:#22844b">●</span> 选中&nbsp;&nbsp;&nbsp;<span style="color:#cc7026">●</span> 已减面','muted')
        nav_hint = ('中键拖动旋转 · Shift+中键平移 · Ctrl+中键或滚轮缩放\n'
                    '按住右键自由视角：W/S 推进拉远，A/D 平移，Q/E 上下，Shift 加速、Alt 减速\n'
                    '单击选择（Ctrl 增减、Shift 追加）· Ctrl+A 全选 · Ctrl+Z 撤回 · F 前视图 · T 顶视图 · Z 聚焦 · Home 复位 · 7 面数 · Esc 清空选择')
        legend.setToolTip(nav_hint)
        bar.addWidget(legend)
        self.display_mode=QComboBox();self.display_mode.addItems(['实体','网格','网格＋实体'])
        self.display_mode.setAccessibleName('可视化方式')
        self.display_mode.setToolTip('CAD 显示原始边界，已转换部件显示网格布线\n' + nav_hint)
        self.display_mode.currentTextChanged.connect(self._display_mode)
        self.reset_btn=button('复位',lambda:self._viewer().reset(),'textButton')
        self.focus_btn=button('聚焦',lambda:self._viewer().focus_selection(),'textButton')
        self.similar_btn=button('选择相似',self.select_similar,'textButton')
        self.similar_btn.setToolTip('选中一个部件后，把所有相同定义的部件一起选上')
        self.isolate_btn=button('孤立',self.toggle_isolate,'toggleChip');self.isolate_btn.setCheckable(True)
        self.isolate_btn.setToolTip('只显示所选部件（Alt+Q）；再按一次恢复')
        self.hide_converted_btn=button('隐藏已转换',self._toggle_hide_converted,'toggleChip')
        self.hide_converted_btn.setCheckable(True)
        self.rect_btn=button('孔洞矩形',self._toggle_rect,'toggleChip')
        self.rect_btn.setCheckable(True)
        self.rect_btn.setToolTip('进入孔洞修复：把孔洞整个框进一个矩形，松开后孔洞四周重新接到矩形上')
        self.hide_converted_btn.setToolTip('隐藏已经转换过（有布线设置）的部件')
        self.focus_btn.setToolTip('聚焦选中部件（Z）'); self.reset_btn.setToolTip('回到默认视角并查看整个装配（Home）')
        for item in (self.similar_btn,self.isolate_btn,self.hide_converted_btn,self.rect_btn,
                     self.display_mode,self.focus_btn,self.reset_btn):
            bar.addWidget(item);item.setEnabled(False)
        self.shortcut_isolate=QShortcut(QKeySequence('Alt+Q'),self)
        self.shortcut_isolate.activated.connect(self._flip_isolate)
        box.addLayout(bar)
        viewer=QHBoxLayout();viewer.setSpacing(5);box.addLayout(viewer,1)
        self.stack=QStackedWidget();self.empty_view=EmptyView(self.choose);self.preview=Preview()
        self.preview.nodePicked.connect(self._preview_picked)
        self.preview.rectPicked.connect(self.apply_rect_edit)
        self.tree.focusRequested.connect(lambda:self._viewer().focus_selection())
        self.preview.setMinimumSize(260,200);self.stack.addWidget(self.empty_view);self.stack.addWidget(self.preview);viewer.addWidget(self.stack,1)
        # Viewport statistics card (7): floats above whichever page is current.
        self.view_stats=label('','viewportStats');self.view_stats.setParent(self.stack)
        self.view_stats.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.view_stats.move(14,10);self.view_stats.hide();self.stats_wanted=False
        self.stack.currentChanged.connect(lambda _index:self._raise_view_stats())
        self.shortcut_stats=QShortcut(QKeySequence('7'),self)
        self.shortcut_stats.activated.connect(self._toggle_view_stats)
        self.stats=label('','muted',True);self.stats.hide();box.addWidget(self.stats)
        metrics=QFrame();metrics.setObjectName('metrics');grid=QHBoxLayout(metrics);grid.setContentsMargins(17,10,15,10);grid.setSpacing(20)
        self.numbers=[];self.priors=[];self.names=[]
        for title in ('引擎三角面','顶点数','实际保留'):
            stack=QVBoxLayout();stack.setSpacing(1);name=label(title,'metricName');stack.addWidget(name)
            number=label('—','number');prior=label('','prior');stack.addWidget(number);stack.addWidget(prior)
            self.names.append(name);self.numbers.append(number);self.priors.append(prior);grid.addLayout(stack,1)
        self.face_info=label('','muted');self.face_info.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        column.addWidget(self.face_info);self.face_info.hide()
        # The metrics card is the last row of this column, so its bottom edge
        # lines up with the scene tree card on the left.
        column.addWidget(metrics)

    def _viewer(self):
        return self.cad_view if self.cad_view is not None and self.stack.currentWidget() is self.cad_view else self.preview

    def _raise_view_stats(self):
        if self.view_stats.isVisible():
            self.view_stats.raise_()

    def _toggle_view_stats(self):
        self.stats_wanted = not getattr(self, 'stats_wanted', False)
        self._refresh_view_stats()

    def _refresh_view_stats(self):
        """Show the card only when the user asked for it and something is selected."""
        if getattr(self, 'stats_wanted', False) and self.tree.checked_nodes:
            self._update_view_stats()
            self.view_stats.show()
            self.view_stats.raise_()
        else:
            self.view_stats.hide()

    def _update_view_stats(self):
        chosen = sorted(self.tree.checked_nodes)
        if not chosen:
            return
        rows = [self.tree.rows.get(i, {}) for i in chosen]
        tris = sum(int(r.get('triangles') or r.get('source_triangles') or 0) for r in rows)
        verts = sum(int(r.get('vertices') or r.get('source_vertices') or 0) for r in rows)
        if len(rows) == 1:
            row = rows[0]
            if not tris:
                text = f"{row.get('name') or '部件'}\n未转换（还没有网格）"
            else:
                text = f"{row.get('name') or '部件'}\n三角面 {tris:,}　顶点 {verts:,}"
                source = int(row.get('source_triangles') or 0)
                if source and source != tris:
                    text += f"\n基础三角面 {source:,}"
        else:
            text = f"已选 {len(rows)} 个部件\n三角面 {tris:,}　顶点 {verts:,}"
        self.view_stats.setText(text)
        self.view_stats.adjustSize()
        self.view_stats.move(14, 10)

    def _install_shortcuts(self):
        for keys,slot in ((QKeySequence.SelectAll,self.select_all_parts),
                          (QKeySequence.Undo,self.undo_last),
                          (QKeySequence('Ctrl+Shift+A'),self.clear_selection)):
            QShortcut(keys,self).activated.connect(slot)

    def select_all_parts(self):
        if self.is_busy or not self.displayed:return
        self.tree.set_checked(list(self.tree.rows))

    def clear_selection(self):
        if self.is_busy:return
        self.tree.set_checked([])

    def _push_undo(self,edits):
        """Remember the rules of the parts this task is about to change."""
        if not edits or not self.displayed:return
        self.undo_stack.append({
            'rules':{str(k):dict(v) for k,v in (self.displayed.get('rules') or {}).items()},
            'nodes':[int(k) for k in edits]})
        del self.undo_stack[:-20]

    def undo_last(self):
        if self.proc or not self.displayed:
            self.status.setText('正在处理，稍后再撤回。');return
        # inside the hole view Ctrl+Z belongs to the mesh: it takes back the last
        # patch instead of a conversion the artist cannot even see right now
        node=getattr(self,'edit_node',None)
        if self.preview.edit_mode and node is not None \
                and (self.tree.rows.get(node) or {}).get('variant'):
            self._record_task('edit',edits={str(node):{'undo':True}})
            return
        if not self.undo_stack:
            self.status.setText('没有可撤回的转换。');return
        snapshot=self.undo_stack.pop()
        previous=snapshot['rules']
        edits={}
        for node in snapshot['nodes']:
            key=str(node)
            edits[key]=dict(previous[key]) if key in previous else {'reset':True}
        if not edits:return
        self.tree.set_checked(set(snapshot['nodes']))
        self._record_task('apply',edits=edits)

    def _preview_picked(self,node,mode):
        """A click in the mesh preview must not change the selection while editing.

        The edit view loads a single-part GLB whose node ids are local (0..n), so
        a pick there would clear or replace the assembly selection and disable
        the edit mode button.
        """
        if self.preview.edit_mode:return
        self.tree.pick_occurrence(node,mode)

    def _toggle_rect(self, checked):
        if self.is_busy:
            self.rect_btn.setChecked(False)
            return
        if not checked:
            self.preview.edit_mode=False
            self._refresh_view()
            self._buttons()
            return
        if (not self.displayed or not self.displayed.get('cad')
                or len(self.tree.checked_nodes)!=1):
            self.rect_btn.setChecked(False)
            self.status.setText('孔洞修复需要先勾选一个已转换的部件。')
            return
        node=next(iter(self.tree.checked_nodes))
        variant=(self.tree.rows.get(node) or {}).get('variant')
        if not variant:
            self.rect_btn.setChecked(False)
            self.status.setText('该部件还没有网格，请先点「转换所选部件」。')
            return
        self.edit_node=node
        self._show_edit_part()
        self._carry_camera()

    def _node_world(self,node):
        """Instance transform (millimetres, Z up) built the same way CadView does."""
        import numpy as np
        rows={int(r['id']):r for r in (self.displayed.get('tree') or [])}
        chain,seen=[],set()
        current=int(node)
        while current in rows and current not in seen:
            seen.add(current);row=rows[current];chain.append(row);current=row.get('parent')
        world=np.eye(4)
        for row in reversed(chain):
            step=np.eye(4)
            step[:3]=np.asarray(row['local'],dtype=float).reshape(3,4)
            world=world@step
        return world

    def _carry_camera(self):
        """Copy the CAD camera into the part-local edit view, so nothing jumps.

        The edit view shows one part in its own metres, Z up; the CAD view works
        in millimetres, Z up, with the instance matrix applied. Both share the up
        axis, so only the instance transform and the unit change are needed to
        keep the same framing instead of resetting to a default.
        """
        view=self.cad_view
        if view is None or getattr(view,'nav',None) is None:return
        try:
            import numpy as np
            world=self._node_world(getattr(self,'edit_node',0))
            nav=view.nav
            rotation=np.asarray(world,dtype=float)[:3,:3]
            scale=float(np.linalg.norm(rotation[:,0])) or 1.0
            pivot=np.linalg.solve(world,np.append(np.asarray(nav.pivot,dtype=float),1.0))[:3]
            self.preview.nav.pivot=pivot/1000.0
            self.preview.nav.distance=float(nav.distance)/(1000.0*scale)
            self.preview.nav.set_back((rotation/scale).T@np.asarray(nav.basis()[2],dtype=float))
            self.preview.nav._clamp_distance()
            self.preview.update()
        except Exception as exc:
            self.log.appendPlainText('摄像机保持：'+str(exc))

    def _show_edit_part(self):
        node=getattr(self,'edit_node',None)
        if node is None or not self.displayed:return
        variant=(self.tree.rows.get(node) or {}).get('variant')
        if not variant:return
        store=self.displayed.get('store')
        if not store:return
        part=Path(store)/(variant+'.glb')
        mode=(self.displayed.get('rules') or {}).get(str(node),{}).get('mode','triangles')
        # A multi-million-triangle part cannot be re-merged into n-gons just to
        # place a rectangle, and the wait would read as "the button does
        # nothing". Drawing only needs the triangles, so big parts open flat.
        faces=int((self.tree.rows.get(node) or {}).get('triangles') or 0)
        if mode!='triangles' and faces>1_200_000:
            self.log.appendPlainText(f'该部件有 {faces:,} 个三角面，孔洞矩形视图按三角面显示以保证可操作；补面结果不受影响。')
            mode='triangles'
        try:
            # keep_camera: entering the edit view must not jump the viewport
            try:
                self.preview.load(part,polygon_mode=mode,keep_camera=True)
            except Exception as exc:
                # A huge part can exceed the n-gon rebuild budget. Drawing the
                # rectangle only needs the triangles, so fall back instead of
                # leaving the button doing nothing.
                if mode=='triangles':raise
                self.log.appendPlainText(f'该部件无法用多边面预览（{exc}），已改用三角面显示，补面不受影响。')
                self.preview.load(part,polygon_mode='triangles',keep_camera=True)
            # Part meshes are Z up, unlike the exported scenes the preview
            # normally shows. A first load still rebuilds the navigator, so the
            # frame is adopted afterwards; that keeps the view direction and
            # lets the F/T axis views agree with the CAD viewport.
            self.preview.set_up('z')
        except Exception as exc:
            self.status.setText('无法打开该部件的网格预览：'+str(exc));return
        # 网格＋实体：孔洞和线框都能看清
        self.display_mode.setCurrentText('网格＋实体')
        self.preview.wire=True;self.preview.overlay=True
        self.preview.edit_mode=True
        self.preview.update()
        self.stack.setCurrentWidget(self.preview)
        self.preview_title.setText('孔洞修复 · 把孔洞框进矩形')
        self.status.setText('把孔洞整个框进一个矩形，松开后孔洞四周重新接到矩形上；再点一次「孔洞矩形」退出。')

    def apply_rect_edit(self,node,spec):
        if self.proc:
            self.status.setText('正在处理上一个任务，稍后再框。');return
        if not self.displayed:return
        # The edit view holds one part on its own, so the node the picker sees is
        # that file's node 0 — never a part id of the assembly tree. The part
        # being edited is the one the view was opened for.
        target=getattr(self,'edit_node',None)
        if target is None:target=node
        key=str(int(target))
        if not (self.tree.rows.get(int(target)) or {}).get('variant'):
            self.status.setText('该部件还没有网格，请先转换。');return
        self.edit_node=int(target)
        # A failure inside this slot would only reach stderr (pythonw has none),
        # and the drag would look like it did nothing at all.
        try:
            self._record_task('edit',edits={key:{'ops':{'rect_patch':spec}}})
        except Exception as exc:
            self.status.setText('补面没有提交：'+str(exc))
            self.log.appendPlainText('补面没有提交：'+str(exc))

    def _toggle_sort(self, checked):
        self.tree.set_sort_by_faces(bool(checked))
        self.status.setText('已按面数排序：已转换的在前。' if checked else '已恢复原始排序。')

    def _toggle_search(self, checked):
        self.search_row.setVisible(bool(checked))
        if checked:
            self.search_edit.setFocus()
            self._search_changed(self.search_edit.text())
        else:
            self.search_edit.clear()
            self.tree.filter('')

    def _search_changed(self, text):
        if not getattr(self, 'search_btn', None) or not self.search_btn.isChecked():
            return
        self.tree.filter(text)
        visible = sum(1 for item in self.tree.row_items.values() if not item.isHidden())
        total = len(self.tree.row_items)
        self.status.setText(f'搜索“{text.strip()}”：{visible}/{total} 个节点可见。'
                            if text.strip() else '输入名称开始搜索。')

    @staticmethod
    def _similar_signature(row):
        name = re.sub(r'[-_ ]?\d+$', '', (row.get('name') or '').strip()).lower()
        return (row.get('cad_faces') or 0, row.get('source_triangles') or 0, name)

    def select_similar(self):
        rows = self.tree.rows
        chosen = {i for i in self.tree.checked_nodes if i in rows}
        if not chosen:
            self.status.setText('先选中一个部件，再点「选择相似」。')
            return
        keys = {rows[i].get('definition') for i in chosen}
        targets = {i for i, row in rows.items()
                   if row.get('mesh') is not None and row.get('definition') in keys}
        if len(targets) <= len(chosen):
            signatures = {self._similar_signature(rows[i]) for i in chosen}
            targets = {i for i, row in rows.items()
                       if row.get('mesh') is not None and self._similar_signature(row) in signatures}
        self.tree.set_checked(self.tree.checked_nodes | targets)
        self.status.setText(f'已选中 {len(targets)} 个相似部件。')

    def _flip_isolate(self):
        self.isolate_btn.setChecked(not self.isolate_btn.isChecked())
        self.toggle_isolate()

    def toggle_isolate(self):
        if self.isolate_btn.isChecked():
            chosen = {i for i in self.tree.checked_nodes if i in self.tree.rows}
            if not chosen:
                self.isolate_btn.setChecked(False)
                self.status.setText('孤立：先选中要保留的部件。')
                self._update_visibility()
                return
            self.isolated_nodes = chosen
        else:
            self.isolated_nodes = set()
        self._update_visibility()
        self.status.setText(f'孤立视图：只显示 {len(self.isolated_nodes)} 个部件（Alt+Q 恢复）。'
                            if self.isolated_nodes else '已退出孤立视图。')

    def _toggle_hide_converted(self, checked):
        self.hide_converted = bool(checked)
        self._update_visibility()

    def _update_visibility(self):
        """Isolate and hide-converted both translate into one hidden-node set."""
        if not self.displayed or 'project' not in self.displayed:
            return
        rows = self.tree.rows or {}
        hidden = set()
        if self.isolated_nodes:
            hidden |= {i for i, row in rows.items() if row.get('mesh') is not None
                       and i not in self.isolated_nodes}
        if self.hide_converted:
            rules = self.displayed.get('rules') or {}
            hidden |= {i for i in rows if str(i) in rules}
        try:
            self._viewer().set_hidden(hidden)
        except Exception as exc:  # noqa: BLE001
            self.log.appendPlainText('可见性切换：' + str(exc))
        if hasattr(self, 'hide_converted_btn'):
            self.hide_converted_btn.setToolTip(
                '恢复显示已转换部件' if self.hide_converted else '隐藏已经转换过（有布线设置）的部件')

    def _display_mode(self, mode):
        self.preview.overlay=(mode=='网格＋实体');self.preview.wire=(mode!='实体');self.preview.update()
        if self.cad_view is not None and self.stack.currentWidget() is self.cad_view:
            try:self.cad_view.display_mode(mode)
            except Exception as exc:
                self.view_error=str(exc);self.log.appendPlainText('CAD 显示方式：'+str(exc));self._metrics()

    def _cad_scene(self, result, choice):
        if self.cad_view is None:
            from .cad_view import CadView
            self.cad_view=CadView();self.stack.addWidget(self.cad_view)
            self.cad_view.nodePicked.connect(self.tree.pick_occurrence)
        self.stack.setCurrentWidget(self.cad_view)
        self.cad_view.display_mode(self.display_mode.currentText());self.cad_view.set_scene(result,choice,self.format.currentText())
        if getattr(self.cad_view,'view_error',None):
            raise RuntimeError(self.cad_view.view_error)
        self.cad_view.pick_enabled=not self.is_busy;self.cad_view.select_nodes(self.tree.checked_nodes)

    def _sync_input(self):
        count=len(self.items)
        self.start_btn.setEnabled(bool(count) and self.proc is None)
        self.empty_view.title.setText('正在打开模型' if self.proc and self.action=='load' else '拖入 STEP / STP 模型')
        self.empty_view.note.hide()
        self.empty_view.choose.setVisible(True)
        if count:
            src=Path(self.items[-1])
            self.add_btn.setText(self.add_btn.fontMetrics().elidedText(src.name,Qt.ElideMiddle,218))
            self.add_btn.setToolTip(str(src)+'\n点击可继续添加模型')
            try:
                size=src.stat().st_size/1048576
                self.input_note.setText(f'{count} 个文件  ·  {size:.2f} MiB' if count==1 else f'{count} 个文件')
            except OSError:
                self.input_note.setText(f'{count} 个文件')
        else:
            self.add_btn.setText('打开 STEP / STP…');self.add_btn.setToolTip('选择一个或多个 STEP / STP 文件')
            self.input_note.setText('')
        self.list_btn.setEnabled(bool(count) and self.proc is None)

    def _reopen_result(self,item):
        if not self.proc:
            self.add_files([self.items[self.queue.row(item)]])

    def _switch_doc(self,index):
        key=self.doc_combo.itemData(index)
        if key and not self.proc and key in self.documents:
            self._adopt(self.documents[key])

    def _refresh_view(self, *, reset_camera=False):
        """Show the current state: CAD occurrences where nothing was applied yet,
        the processed variant where it was."""
        if not self.displayed:return
        result=self.displayed
        if result.get('cad'):
            if self.preview.edit_mode and self.stack.currentWidget() is self.preview:
                # Editing one part in the mesh view: refreshing the CAD scene here
                # would rebuild every occurrence and throw the user out of the frame.
                self._update_visibility();self._metrics();return
            try:
                self._cad_scene(result,'处理后网格');self.view_error=None
            except Exception as exc:
                self.view_error=str(exc);self.log.appendPlainText('CAD 视图：'+str(exc));self.status.setText(str(exc))
            self._update_visibility();self._metrics();return
        self.stack.setCurrentWidget(self.preview)
        path=result.get('preview')
        if not path:return
        if 'project' not in result:
            self.preview.load(path,polygon_mode=result.get('mesh_output',{}).get('requested_mode','triangles'),keep_camera=True)
            return
        modes={int(i):r['mode'] for i,r in result['rules'].items() if r['mode']!='triangles'}
        state=(path,tuple(sorted(modes.items())))
        if self.preview_key != state or reset_camera:
            try:
                self.preview.load(path,polygon_mode='triangles',node_modes=modes,keep_camera=not reset_camera)
                self.preview_key=state;self.view_error=None
            except Exception as exc:
                self.preview_key=None;self.view_error=str(exc)
                self.log.appendPlainText('预览读取失败：'+str(exc))
                self.status.setText('预览读取失败：'+str(exc))
        self.preview.reduced_nodes={r['id'] for r in result['tree'] if r['triangles'] < r['source_triangles']}
        self.preview.select_nodes(self.tree.checked_nodes)
        self._update_visibility()
        self._metrics()

    def _adopt(self,result):
        key=result['project'];same=bool(self.displayed and self.displayed.get('project')==key)
        # A draft and its saved record refer to the exact same occurrence IDs.
        for prior, doc in list(self.documents.items()):
            if prior != key and doc.get('import_only') and doc['project_id']==result['project_id']:
                idx=self.doc_combo.findData(prior)
                if idx>=0:self.doc_combo.setItemData(idx,key)
                self.outputs.update({i:key for i,v in self.outputs.items() if v==prior})
                if self.tree.project==prior:
                    self.tree.project=key; same=True
                del self.documents[prior]
        if not same:
            # A draft becomes a saved record under a new path: same project, keep
            # the undo history. A different project id starts a fresh one.
            if not self.displayed or self.displayed.get('project_id')!=result.get('project_id'):
                self.undo_stack=[]
            self.previous_selection=set();self.draft_touched=False
            self.isolated_nodes=set();self.isolate_btn.setChecked(False)
        self.documents[key]=result
        self.displayed=result
        self.doc_combo.blockSignals(True)
        idx=self.doc_combo.findData(key)
        if idx<0:
            self.doc_combo.addItem(result['source'],key)
            idx=self.doc_combo.count()-1
        self.doc_combo.setItemData(idx,result.get('source_path') or key,Qt.ToolTipRole)
        self.doc_combo.setCurrentIndex(idx);self.doc_combo.blockSignals(False)
        self.doc_combo.setVisible(self.doc_combo.count()>1)
        self.format.blockSignals(True);self.format.setCurrentText(result['preferred_format']);self.format.blockSignals(False)
        self.export_blender.setChecked(result.get('blender_compatible',False))
        self.steps.choices[self.step_names[1]].setEnabled(True)
        self.steps.setCurrentText(self.step_names[1])
        self.preview.compact_hud=True
        self.preview.hud.setWordWrap(False);self.preview.hud.setAttribute(Qt.WA_TransparentForMouseEvents,False)
        self.tree.set_parts(key,result['tree'],result['rules'])
        if not result.get('cad'):self.stack.setCurrentWidget(self.preview)
        for w in (self.display_mode,self.reset_btn):w.setEnabled(True)
        self.format_changed(redraw=False)
        self._refresh_view(reset_camera=not same)
        self.preview_title.setText('CAD 装配' if result.get('cad') else '装配视图')
        if result.get('cad'):
            self._buttons();return
        # The per-primitive cache rebuilds old combinations on demand. Retain
        # only assembled GLBs still displayed by an open work record.
        referenced={Path(d['preview']) for d in self.documents.values() if d.get('preview')}
        cache=self.session/'cache'
        path=Path(result['preview'])
        if path.is_relative_to(cache):
            for candidate in path.parent.glob('mesh-*.glb'):
                if candidate not in referenced:
                    try:candidate.unlink()
                    except OSError:pass
        self._buttons()

    def _metrics(self):
        r=self.displayed
        if not r or 'project' not in r:return
        if r.get('cad'):
            self._cad_metrics(r);return
        self.names[0].setText('引擎三角面');self.names[2].setText('实际保留')
        base=r['base_triangles'];base_v=r['base_vertices']
        geom=self.preview.geometry
        summary=geom.summary if geom and self.preview_key else {}
        current_file=(r['task']=='export' and Path(r['output']).suffix.lower()=='.'+self.format.currentText().lower())
        tris=summary.get('triangles',r['triangles'])
        verts=summary.get('vertices',r['vertices'])
        counts=summary.get('instance_polygon_counts',{})
        if current_file:
            counts=r['file_counts'];tris=counts['engine_triangles'];verts=counts['vertices']
        self.numbers[0].setText(f'{tris:,}');self.numbers[1].setText(f'{verts:,}')
        self.numbers[2].setText(f'{tris/base:.1%}' if base else '—')
        self.priors[0].setText(f'基础  {base:,}');self.priors[1].setText(f'基础  {base_v:,}')
        self.priors[2].setText(f"已设置 {len(r['rules'])} 个部件")
        for prior in self.priors:
            prior.setVisible(not r.get('import_only'))
        self.names[1].setText('FBX 控制点' if current_file and self.format.currentText()=='FBX' else '网格顶点')
        self.face_info.show()
        prefix='文件面数' if current_file else '预览面数'
        histogram=counts.get('side_histogram') if current_file else summary.get('side_histogram')
        self._face_counts(prefix, counts, histogram, tris)
        self.stats.setText(f"{r['nodes']} 个节点 · 基础三角面 {base:,} → 当前 {tris:,}")
        self.stats.setToolTip(r['project'])
        self.stats.setVisible(bool(self.view_error))
        if self.view_error:self.stats.setText('预览读取失败：'+self.view_error)

    def _cad_metrics(self,r):
        rows=[x for x in r['tree'] if x['definition'] is not None]
        done=[x for x in rows if x['variant']]
        self.face_info.hide();self.stats.setVisible(bool(self.view_error))
        if self.view_error:self.stats.setText('CAD 视图：'+self.view_error)
        if not done:
            fields=[('CAD 曲面',f"{sum(x['cad_faces'] for x in rows):,}"),('部件',f'{len(rows):,}'),('已转换',f'{len(done):,}')]
        else:
            fields=[('已转换三角面',f"{r['triangles']:,}"),('已转换顶点',f"{r['vertices']:,}"),('已转换部件',f'{len(done)} / {len(rows)}')]
            # The viewport keeps showing the CAD scene, so surface the written
            # polygon distribution as a line of text instead of a view mode.
            if r.get('task')=='export' and 'file_counts' in r:
                counts=r['file_counts']
                self._face_counts('文件面数',counts,counts.get('side_histogram'),counts.get('triangles',0))
                self.face_info.show()
        for idx,(name,value) in enumerate(fields):
            self.names[idx].setText(name);self.numbers[idx].setText(value);self.priors[idx].hide()

    def _face_counts(self, prefix, counts, histogram, triangles):
        if not histogram and not counts.get("ngons"):
            histogram = {"3": counts.get("triangles", triangles), "4": counts.get("quads", 0)}
        distribution = sorted((int(k), n) for k, n in (histogram or {}).items() if n)
        fields = [f"{prefix} {counts.get('polygons', triangles):,}"]
        if distribution:
            fields.append(f"最大 {distribution[-1][0]} 边")
        self.face_info.setText("　·　".join(fields))
        detail = "　".join(f"{sides} 边 × {count:,}" for sides, count in distribution)
        self.face_info.setToolTip((self.face_info.text() + "\n" + detail).rstrip())

    def selected(self):
        chosen=self.tree.checked_nodes
        keep_draft=self.draft_touched and bool(chosen & self.previous_selection)
        self.previous_selection=set(chosen)
        self.draft_touched=keep_draft
        self._viewer().select_nodes(chosen)
        if not self.displayed or 'project' not in self.displayed:return
        rules=self.displayed['rules']
        n=len(chosen)
        if n:
            values={(r['ratio'],r['mode']) for i in chosen for r in (rules.get(str(i),DEFAULT),)}
            if len(values)==1 and not keep_draft:
                ratio,mode=next(iter(values))
                self.updating_controls=True
                try:
                    self.retain_ratio.setValue(ratio)
                    self.polygon_mode.setCurrentIndex(self.polygon_mode.findData(mode))
                finally:self.updating_controls=False
            before=sum(self.tree.rows[i]['source_triangles'] for i in chosen)
            after=sum(self.tree.rows[i]['triangles'] for i in chosen)
            mixed=' · 设置不同' if len(values)>1 else ''
            if self.displayed.get('cad') and any(not self.tree.rows[i]['variant'] for i in chosen):
                faces=sum(self.tree.rows[i]['cad_faces'] for i in chosen)
                self.selection_note.setText(f'已选 {n} 个 · {faces:,} 个 CAD 曲面'+mixed)
            else:self.selection_note.setText(f'已选 {n} 个 · 三角面 {before:,} → {after:,}'+mixed)
        else:
            self.selection_note.setText('点击模型或场景树选择部件')
        self._refresh_view_stats()
        self._buttons()

    def _draft_edited(self,*_):
        if not self.updating_controls and self.tree.checked_nodes and self.displayed:
            self.draft_touched=any(rule != self.displayed['rules'].get(i,DEFAULT) for i,rule in self._edit_options().items())
            self._buttons()

    def _buttons(self):
        enabled=not self.is_busy
        doc=bool(self.displayed and 'project' in self.displayed)
        selected=doc and bool(self.tree.checked_nodes)
        self.focus_btn.setEnabled(bool(selected));self.preview.pick_enabled=bool(enabled and doc)
        if self.cad_view is not None:self.cad_view.pick_enabled=bool(enabled and doc)
        for w in (self.apply_btn,self.restore_btn,self.retain_ratio,self.rate_slider):
            w.setEnabled(enabled and selected)
        self.restore_btn.setEnabled(bool(enabled and selected and any(str(i) in self.displayed['rules'] for i in self.tree.checked_nodes)))
        self.polygon_mode.setEnabled(enabled and selected)
        self.export_btn.setEnabled(enabled and doc and not self.draft_touched)
        self.export_btn.setToolTip('请先应用所选部件的修改，或清空勾选以放弃本次修改。' if self.draft_touched else '导出当前整套装配以及已经应用的部件设置')
        self.format.setEnabled(enabled and doc)
        self.export_blender.setEnabled(enabled and doc and self.format.currentText()=='FBX')
        self.clear_sel_btn.setEnabled(enabled and selected)
        self.select_all_btn.setEnabled(enabled and doc)
        self.similar_btn.setEnabled(enabled and selected)
        self.isolate_btn.setEnabled(enabled and bool(selected or self.isolated_nodes))
        self.hide_converted_btn.setEnabled(enabled and doc)
        # 孔洞矩形需要"文档 + 选中（或已在该模式里）"
        self.rect_btn.setEnabled(bool(enabled and doc and (selected or self.rect_btn.isChecked())))
        self.sort_btn.setEnabled(enabled and doc)
        self.search_btn.setEnabled(enabled and doc)
        self.steps.choices[self.step_names[1]].setEnabled(enabled and doc)

    def base_format_changed(self,*_):
        fbx=self.base_format.currentText()=='FBX'
        self.fbx_blender.setEnabled(fbx and not self.is_busy);self.fbx_blender.setVisible(fbx)

    def format_changed(self,*_,redraw=True):
        is_fbx=self.format.currentText()=='FBX'
        self.export_blender.setVisible(is_fbx)
        self.update_polygon_note();self._buttons()
        if redraw and self.displayed and 'project' in self.displayed:
            self._refresh_view()

    def tick(self):
        if self.proc:
            elapsed=int(time.monotonic()-self.started_at);self.status.setText(f'{self.stage} · 已用时 {elapsed//60:02d}:{elapsed%60:02d}')
    def update_polygon_note(self,*_):
        mode=self.polygon_mode.currentData()
        self.polygon_note.setText('GLB 导出三角面，FBX 可保留所选布线。')
        self.polygon_note.setVisible(self.format.currentText()=='GLB' and mode!='triangles')
    def update_retain_note(self,*_):
        value=self.retain_ratio.value()
        self.rate_slider.setValue(round(value*100))
        self.retain_note.setText('100% · 保留基础网格，不减面。' if value==1 else
                                 f'网格目标 {value:.0%} · 自动曲面角度 {slider_angle(value):g}°。')
        self.rate_slider.setToolTip(self.retain_note.text())
    def choose(self):
        files,_=QFileDialog.getOpenFileNames(self,'选择工业模型','','STEP 模型 (*.step *.stp *.STEP *.STP)');self.add_files(files)
    def add_files(self,files):
        if self.proc:return
        for f in files:
            p=Path(f).resolve()
            if not p.is_file() or p.suffix.lower() not in ('.step','.stp'):
                continue
            if str(p) not in self.items:
                self.items.append(str(p));self.queue.addItem(p.name);self.queue.item(self.queue.count()-1).setToolTip(str(p))
            index=self.items.index(str(p))
            key=self.outputs.get(index)
            if key in self.documents:
                self._adopt(self.documents[key])
            elif index not in self.pending_imports:
                self.pending_imports.append(index)
        self._sync_input()
        if self.pending_imports:self.import_timer.start(0)

    def _begin_import(self):
        if self.proc or not self.pending_imports:return
        self.queue_action='load'; self.todo,self.pending_imports=self.pending_imports,[]
        self.cancelled=False;self.successes=self.failures=0
        self.next()
    def clear(self):
        if self.proc:return
        self.import_timer.stop();self.pending_imports.clear()
        self.items.clear();self.queue.clear();self.outputs.clear()
        self.list_btn.setChecked(False);self.file_panel.hide();self._sync_input()
        self.status.setText('已清空输入列表。')
    def choose_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'选择输出文件夹')
        if folder:self.folder.setText(folder)
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
    def dropEvent(self,e):
        if not self.proc:self.add_files([u.toLocalFile() for u in e.mimeData().urls()]);e.acceptProposedAction()
    def show_result(self,result):
        if 'project' in result:
            self._adopt(result);return
        mesh_output=result.get('mesh_output',{})
        polygon_mode=mesh_output.get('requested_mode','triangles')
        self.displayed=result
        self.stack.setCurrentWidget(self.preview)
        try:
            self.preview.load(result['preview'],polygon_mode=polygon_mode)
        except Exception as exc:
            self.log.appendPlainText('文件已导出，预览读取失败：'+str(exc))
        for item in (self.display_mode,self.reset_btn):item.setEnabled(True)
        self.preview_title.setText('导出拓扑预览（基于源网格）' if polygon_mode!='triangles' else '三维预览')
        repaired=sum(x['recovered_faces'] for x in result.get('mesh_audit',{}).get('repairs',[]))
        self.stats.setText(f"{result['triangles']:,} 三角形  ·  {result['nodes']:,} 源节点  ·  {result['output_bytes']/1048576:.2f} MiB  ·  {result['elapsed_seconds']:.2f} 秒\n自动修复 {repaired} 个曲面 · 未网格化曲面 {result['missing_faces']} · "+Path(result['output']).name)
        unresolved=result.get('mesh_audit',{}).get('edge_conformity_unresolved_parts',0)
        if unresolved:self.stats.setText(self.stats.text()+f'\n{unresolved} 个部件的修复边界尚需检查，详见报告。')
        mesh_audit=result.get('mesh_audit',{})
        geometric_fixes=mesh_audit.get('cone_geometry_flips',0)
        normal_fixes=mesh_audit.get('pole_normal_nodes_corrected',0)
        if geometric_fixes or normal_fixes:self.stats.setText(self.stats.text()+f'\n锥面方向校正 {geometric_fixes} 处 · 尖端法线校正 {normal_fixes} 处')
        if mesh_audit.get('cone_inversions_after',0):self.stats.setText(self.stats.text()+f"\n{mesh_audit['cone_inversions_after']} 处锥面方向异常仍需检查，详见报告。")
        remaining_zero=result.get('mesh_quality',{}).get('active_instance_counts',{}).get('exact_zero_area_triangles',0)
        if remaining_zero:self.stats.setText(self.stats.text()+f'\n导出网格仍有 {remaining_zero} 个零面积三角形，详见报告。')
        if result.get('fbx_export',{}).get('blender_compatible'):
            helpers=result['fbx_export'].get('transform_helper_nodes',0)
            self.stats.setText(self.stats.text()+f'\n已采用 Blender 兼容变换；增加 {helpers} 个辅助节点。')
        if polygon_mode=='ngons':
            self.stats.setText(self.stats.text()+f"\nFBX 文件面数 {mesh_output.get('polygons',0):,}，其中五边及以上 {mesh_output.get('ngons',0):,}，四边 {mesh_output.get('quads',0):,}，三边 {mesh_output.get('triangles',0):,}。")
        elif polygon_mode=='quads_triangles':
            self.stats.setText(self.stats.text()+f"\nFBX 文件面数 {mesh_output.get('polygons',0):,}，其中四边 {mesh_output.get('quads',0):,}，三边 {mesh_output.get('triangles',0):,}。")
        elif polygon_mode=='quads':
            self.stats.setText(self.stats.text()+f"\nFBX 唯一几何：{mesh_output.get('quads',0):,} 四边面 + {mesh_output.get('triangles',0):,} 三角面；首行三角数为细分前基础网格。")
            self.stats.setText(self.stats.text()+'\n导出拓扑预览基于源网格，尚非 FBX 回读验证。')
        reduction=result.get('simplification')
        if reduction:
            self.stats.setText(self.stats.text()+f"\n减面（唯一几何）：{reduction['source_triangles']:,} → {reduction['output_triangles']:,} 三角面；目标保留 {reduction['requested_ratio']:.0%}，实际保留 {reduction['actual_ratio']:.1%}。")
            detail = reduction.get('local_detail', {})
            removed = detail.get('attached_triangles_removed', 0) + detail.get('small_component_triangles_removed', 0)
            if removed:
                self.stats.setText(self.stats.text()+f"\n局部细节另减 {removed:,} 面（主体上的细节 {detail['attached_regions']:,} 处，小连通件 {detail['small_components']:,} 个）。")
            if reduction['actual_ratio']>reduction['requested_ratio']+.005:
                self.stats.setText(self.stats.text()+'\n局部外形或材质接缝需要更多三角面，实际保留面数高于目标。')
        self.stats.setToolTip(result['output'])
        r=result.get('simplification', {})
        before=r.get('source_triangles',result['triangles'])
        source_vertices=r.get('source_vertices')
        final_faces=mesh_output.get('engine_triangles',r.get('output_triangles',result['triangles']))
        final_vertices=mesh_output.get('export_vertices',r.get('output_vertices'))
        actual=final_faces/before if before else 1.
        self.numbers[0].setText(f'{final_faces:,}')
        self.numbers[1].setText(f'{final_vertices:,}' if final_vertices is not None else '—')
        self.numbers[2].setText(f'{actual:.1%}')
        self.priors[0].setText(f'原始  {before:,}')
        self.priors[1].setText(f'原始  {source_vertices:,}' if source_vertices is not None else '')
        self.priors[2].setText(f"减面目标  {r.get('requested_ratio',1.):.0%}")
        self.names[1].setText('FBX 控制点' if str(result['output']).lower().endswith('.fbx') else 'GLB 顶点')
        self.names[2].setToolTip('引擎等效三角面数 ÷ CAD 基础三角面数。一个 N 边面在引擎中按 N−2 个三角面计。')
        self.face_info.setVisible(str(result['output']).lower().endswith('.fbx') and 'polygons' in mesh_output)
        self._face_counts('文件面数', mesh_output, mesh_output.get('side_histogram'), mesh_output.get('triangles',0))
        self.log.appendPlainText(self.stats.text())
        warnings=[]
        if polygon_mode!='triangles':warnings.append('FBX 预览由导出前网格生成。')
        if unresolved: warnings.append(f'{unresolved} 个部件的修复边界需要检查。')
        if remaining_zero:warnings.append(f'输出含 {remaining_zero} 个零面积三角形。')
        self.status.setToolTip(' '.join(warnings))
        self.preview_title.setToolTip(' '.join(warnings))
    def busy(self,value):
        self.is_busy=value
        for w in (self.add_btn,self.clear_btn,self.base_format,self.up,self.folder,self.browse,self.doc_combo,
                  self.tree,self.open_record_btn,self.advanced_btn,self.steps.choices[self.step_names[0]]):
            w.setEnabled(not value)
        self.cancel_btn.setEnabled(value);self.cancel_btn.setVisible(value)
        self.start_btn.setEnabled(bool(self.items) and not value)
        self.list_btn.setEnabled(bool(self.items) and not value)
        self.empty_view.choose.setEnabled(not value)
        self.base_format_changed();self._buttons()

    def start(self):
        if self.proc or not self.items:return
        self.import_timer.stop();self.pending_imports.clear();self.queue_action='base'
        self.todo=list(range(len(self.items)));self.cancelled=False;self.successes=self.failures=0
        self.next()

    def next(self):
        if not self.todo or self.cancelled:
            self.busy(False)
            self._sync_input()
            if self.cancelled:self.status.setText('任务已取消。')
            elif self.failures:self.status.setText(self.last_error if self.failures==1 and not self.successes and self.last_error else f'完成 {self.successes} 个，失败 {self.failures} 个。')
            elif self.view_error:self.status.setText('模型已读取，视图显示失败：'+self.view_error)
            elif self.displayed:
                if self.resumed_record:
                    # Say what actually happened: no STEP was read again.
                    self.status.setText('已继续上次的工作记录：'+self.resumed_record);self.resumed_record=None
                else:self.status.setText('模型已打开' if self.queue_action=='load' else '基础模型已保存')
            return
        self.current=self.todo.pop(0)
        source=Path(self.items[self.current])
        if self.queue_action=='load':
            # One model, one record. Importing a STEP that already has a work
            # record beside it continues that record instead of writing another
            # copy of the JSON and the whole CAD cache directory.
            directory=Path(self.folder.text()).expanduser() if self.folder.text().strip() else source.parent
            prior=existing_project(directory,source,'.'+self.base_format.currentText().lower())
            if prior is not None:
                self.resuming=True
                self.resumed_record=prior.name
                self.queue.item(self.current).setText('继续 ·  '+source.name)
                self.log.appendPlainText('已有该模型的工作记录，直接继续：'+prior.name)
                self.open_record(prior)
                return
            folder=self.cad_drafts/uuid.uuid4().hex
            self._start_load(source,folder)
            return
        folder=Path(self.folder.text()).expanduser() if self.folder.text().strip() else source.parent
        dest=available_output(folder,source.stem,'.'+self.base_format.currentText().lower(),base=True)
        self.queue.item(self.current).setText('转换中  ·  '+source.name)
        draft=self.documents.get(self.outputs.get(self.current), {})
        args=self._commit_arguments(draft,dest) if draft.get('import_only') or draft.get('cad') else self.conversion_arguments(source,dest,self.session/'cache')
        self._start_job('base',args,dest)

    def _start_load(self,source,folder):
        args=['-m','forgebridge.staged','load',str(source),str(folder),'--up','z' if self.up.currentIndex()==0 else 'y']
        self.queue.item(self.current).setText('打开中  ·  '+source.name)
        self._start_job('load',args,folder)
        self.empty_view.title.setText('正在打开模型')

    def _commit_arguments(self,draft,dest):
        args=['-m','forgebridge.staged','commit',draft['project'],str(dest),'--work',str(self.session/'cache')]
        if dest.suffix.lower()=='.fbx' and self.fbx_blender.isChecked():
            args.append('--fbx-blender-compatible')
        return args

    def conversion_arguments(self,source,dest,work):
        args=['-m','forgebridge.staged','base',str(source),str(dest),'--up','z' if self.up.currentIndex()==0 else 'y','--work',str(work)]
        if Path(dest).suffix.lower()=='.fbx' and self.fbx_blender.isChecked():
            args.append('--fbx-blender-compatible')
        return args

    def open_record(self,record=None):
        if self.proc:return
        if not isinstance(record,(str,Path)):
            record,_=QFileDialog.getOpenFileName(self,'打开部件工作记录',self.folder.text(),'STP转换器 工作记录 (*.forgebridge.json)')
        if record:
            self.cancelled=False
            self._start_job('open',['-m','forgebridge.staged','open',str(record),'--work',str(self.session/'cache')],record)

    def _edit_options(self,reset=False):
        edits={}
        for i in self.tree.checked_nodes:
            mode=self.polygon_mode.currentData()
            rule=dict(DEFAULT) if reset else dict(ratio=self.retain_ratio.value(),mode=mode)
            edits[str(i)]=rule
        return edits

    def apply_selection(self,*_,reset=False):
        if self.proc or not self.tree.checked_nodes or not self.displayed:return
        edits=self._edit_options(reset=reset)
        self._push_undo(edits)
        self._record_task('apply',edits=edits,reset=reset)

    def export_assembly(self):
        if self.proc or not self.displayed or self.draft_touched:return
        # An unapplied selection contains draft controls, and only applied rules belong to the export.
        record=Path(self.displayed['project'])
        if self.displayed.get('import_only'):
            source=Path(self.displayed['source_path'])
            directory=Path(self.folder.text()).expanduser() if self.folder.text().strip() else source.parent
            dest=available_output(directory,source.stem,'.'+self.format.currentText().lower())
        else:
            base=Path(record.name.removesuffix('.forgebridge.json'))
            dest=available_output(record.parent,base.stem+'_优化','.'+self.format.currentText().lower())
        self._record_task('export',destination=dest)

    def _record_task(self,action,*,edits=None,destination=None,reset=False):
        record=Path(self.displayed['project'])
        options=dict(revision=self.displayed['revision'],output_format=self.format.currentText(),blender_compatible=self.export_blender.isChecked())
        if edits:options['edits']=edits
        if reset and self.displayed.get('cad'):options['reset']=True
        self.session.mkdir(parents=True,exist_ok=True)
        request=self.session/'request.json';request.write_text(json.dumps(options),encoding='utf-8')
        if action=='apply' and self.displayed.get('import_only'):
            source=Path(self.displayed['source_path'])
            directory=Path(self.folder.text()).expanduser() if self.folder.text().strip() else source.parent
            destination=available_output(directory,source.stem,'.'+self.base_format.currentText().lower(),base=True)
            args=self._commit_arguments(self.displayed,destination)
        else:
            args=['-m','forgebridge.staged',action,str(record)]
            if destination:args.append(str(destination))
            args+=['--work',str(self.session/'cache')]
        args+=['--request',str(request)]
        self.cancelled=False
        self._start_job(action,args,destination or record)

    def _start_job(self,action,args,destination):
        self.action=action;self.dest=Path(destination).resolve()
        self.decoder=codecs.getincrementaldecoder('utf-8')('replace')
        self.started_at=time.monotonic()
        self.stage={'load':'打开模型','base':'保存基础模型','open':'打开工作记录','apply':'转换所选部件','export':'导出装配','edit':'手工编辑网格'}[action]
        self.log.appendPlainText(self.stage+' · '+self.dest.name)
        self.progress.setRange(0,100);self.progress.setValue(0)
        self.partial='';self.worker_temp=None;self.last_error='';self.last_result=None
        self.busy(True)
        self.proc=QProcess(self)
        env=QProcessEnvironment.systemEnvironment();env.insert('PYTHONUTF8','1');env.insert('PYTHONIOENCODING','utf-8')
        self.proc.setProcessEnvironment(env)
        exe=Path(sys.executable);exe=exe.with_name('python.exe') if exe.name.lower()=='pythonw.exe' else exe
        self.proc.setProgram(str(exe));self.proc.setArguments(args);self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read_output);self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.process_error);self.proc.start();self.tick()

    def process_error(self,error):
        if error==QProcess.FailedToStart:
            self.log.appendPlainText('转换进程无法启动：'+self.proc.errorString());self.finished(-1,QProcess.CrashExit)
    def read_output(self):
        if self.proc is None:return
        data=self.decoder.decode(bytes(self.proc.readAllStandardOutput()))
        self.partial+=data
        while '\n' in self.partial:
            line,self.partial=self.partial.split('\n',1)
            if 'FORGEBRIDGE:' in line:
                try:ev=json.loads(line.split('FORGEBRIDGE:',1)[1])
                except ValueError:self.log.appendPlainText(line);continue
                if ev['event']=='progress':
                    if self.action=='apply' and ev['message'].startswith('仅处理所选部件'):self.log.appendPlainText(ev['message'])
                    self.progress.setRange(0,0 if ev['percent']<20 else 100);self.progress.setValue(ev['percent']);self.stage=ev['message'];self.tick()
                elif ev['event']=='error':self.last_error=ev['message'];self.log.appendPlainText('失败：'+self.last_error)
                elif ev['event']=='done':self.last_result=ev['result']
                elif ev['event']=='workspace':self.worker_temp=Path(ev['path'])
            elif line.strip():self.log.appendPlainText(line[-2000:])
    def finished(self,code,status):
        if self.proc is None:return
        self.read_output();self.proc.deleteLater();self.proc=None
        if self.worker_temp and self.worker_temp.name.startswith('.forgebridge-') and self.worker_temp.parent==self.dest.parent:
            shutil.rmtree(self.worker_temp,ignore_errors=True)
        self.progress.setRange(0,100)
        ok=self.last_result is not None and code==0
        action=self.action
        if not ok and action=='edit':
            self.preview.hud.setText('补面失败：'+(self.last_error or '未知错误'))
        self.busy(False)
        if ok:
            result=self.last_result
            self.progress.setValue(100)
            if action in ('base','load'):
                self.successes+=1
                self.outputs[self.current]=result['project']
                self.queue.item(self.current).setText('完成  ·  '+Path(self.items[self.current]).name)
            keep=set()
            if action in ('apply','edit'):
                skipped=list(result.get('fallbacks') or [])
                fallback=[r for r in result['tree'] if r['id'] in self.tree.checked_nodes and r.get('cad_fallback')]
                keep=set(self.tree.checked_nodes)
            self.show_result(result)
            # Converting must not drop the selection: keep working on the same parts.
            if action in ('apply','edit'):
                self.draft_touched=False
                if keep:self.tree.set_checked(keep)
            if action=='apply' and result.get('cad'):
                scope=result['scope'];self.log.appendPlainText(f"选中 {len(scope['selected'])} 个 · 读取 CAD 定义 {len(scope['cad_definitions_read'])} 个 · 复用网格 {scope['reused']} 个")
            if action=='apply':
                msg='已应用所选部件设置。可以勾选下一组部件。'
                if skipped:
                    names='、'.join(item['name'] for item in skipped[:5])
                    more=f' 等 {len(skipped)} 个' if len(skipped)>5 else ''
                    msg=f'已应用设置；{len(skipped)} 个部件未能完整离散，已保持原样：{names}{more}'
                    for item in skipped:
                        self.log.appendPlainText(f"跳过 {item['name']}（节点 {item['id']}）· {item['reason']}")
                elif fallback:
                    msg=f'已应用所选部件设置，其中 {len(fallback)} 个部件使用基础网格减面。'
                    for row in fallback:
                        self.log.appendPlainText(f"{row['name']}（节点 {row['id']}）使用基础网格减面 · {row['cad_fallback']}")
            elif action=='export':
                msg='整套装配已导出：'+result['output']
            elif action=='edit':
                reports=(result.get('mesh_edit') or {})
                removed=sum(int(r.get('removed_faces') or 0) for r in reports.values())
                holes=sum(int(r.get('holes') or 0) for r in reports.values())
                patch=sum(int(r.get('patch_faces') or 0) for r in reports.values())
                if any(r.get('undo') for r in reports.values()):
                    msg='已撤回上一次网格编辑。'
                elif holes:
                    msg=f'已用矩形包住 {holes} 个孔洞：删除 {removed} 个面，补上 {patch} 个三角面。'
                    if any(int(r.get('rectangles') or 1) > 1 for r in reports.values()):
                        msg+='孔洞之间已拉中线分格，每个孔连自己那格的四个角。'
                    if any(r.get('wrapped') for r in reports.values()):
                        msg+='矩形只罩住了一部分孔洞，已自动撑到把孔洞整个包住。'
                else:
                    msg=f'矩形内没有孔洞，已切出 {removed} 个面的开口。'
                for report in reports.values():
                    if report.get('undo'):
                        self.log.appendPlainText('撤回 · 已恢复上一次补面之前的网格')
                        continue
                    self.log.appendPlainText(
                        f"矩形补面 · 矩形 {2*float((report.get('half') or [0,0])[0])*1000:.1f} × "
                        f"{2*float((report.get('half') or [0,0])[1])*1000:.1f} mm / "
                        f"矩形边顶点 {report.get('rect_vertices',0)} / "
                        f"孔洞 {report.get('holes',0)} 个（分格 {report.get('rectangles',1)}） / "
                        f"孔边 {report.get('rim_points_before',0)} → {report.get('hole_vertices',0)} 点 / "
                        f"内圈 {report.get('inner_faces',0)} + 外圈 {report.get('outer_faces',0)} 面 / "
                        f"删除 {report.get('removed_faces',0)} / 剩余 {report.get('faces',0)} 面 / "
                        f"开放边 {report.get('open_edges_after',0)}")
                if self.cad_view is not None:
                    key=(self.tree.rows.get(getattr(self,'edit_node',-1)) or {}).get('variant')
                    self.cad_view.drop_variant(key)
            elif action=='open':
                msg='已恢复工作记录，可继续分组优化。'
            elif action=='load':msg='模型已打开。中键拖动旋转 · Shift+中键平移 · 滚轮缩放 · 按住右键自由视角（W/S 推进）· 单击选择。'
            else:msg='基础模型已保存：'+result['output']
            if action=='edit' and self.preview.edit_mode:
                # Keep the edit view exactly where the user left it: the reload
                # runs with keep_camera, so re-syncing the CAD camera here would
                # throw away the orbit the patch was drawn from.
                self._show_edit_part()
            self.status.setText('模型已读取，视图显示失败：'+self.view_error if self.view_error else msg)
            self.log.appendPlainText(msg)
        else:
            self.progress.setValue(0)
            msg='任务已取消。' if self.cancelled else (self.last_error or '处理进程退出，状态码 '+str(code))
            self.log.appendPlainText(msg);self.status.setText(msg)
            if action in ('base','load'):
                self.failures+=int(not self.cancelled)
                self.queue.item(self.current).setText(('已取消' if self.cancelled else '失败')+'  ·  '+Path(self.items[self.current]).name)
            if action=='load' and self.dest.parent==self.cad_drafts:
                shutil.rmtree(self.dest,ignore_errors=True)
        resumed=False
        if self.resuming and action=='open':
            # Continue with the existing record: no import, no second copy.
            self.resuming=False
            name=Path(self.items[self.current]).name if self.current is not None else ''
            self.queue.item(self.current).setText(('完成  ·  ' if ok else '失败  ·  ')+name)
            if ok:
                self.successes+=1
                resumed=True
                self.outputs[self.current]=result['project']
            else:
                # A damaged record must not block the import: fall back to a
                # fresh read of the STEP instead of leaving the queue stuck.
                self.log.appendPlainText('已有的工作记录无法打开，改为重新导入：'+(self.last_error or ''))
                self._start_load(Path(self.items[self.current]),self.cad_drafts/uuid.uuid4().hex)
                return
        if action in ('base','load') or resumed:
            self.next()

    def cancel(self):
        self.cancelled=True;self.todo=[]
        if self.proc:self.proc.kill()

    def closeEvent(self,event):
        self.import_timer.stop();self.pending_imports.clear()
        if self.proc:
            self.cancel()
            if self.proc:self.proc.waitForFinished(5000)
        if self.cad_view is not None:self.cad_view.close_view()
        shutil.rmtree(self.cad_drafts,ignore_errors=True)
        self.preview.unload()
        shutil.rmtree(self.session,ignore_errors=True)
        event.accept()

_CRASH_STREAM=None

def _install_crash_log():
    """Keep a traceback for hard exits: pythonw has no console to show one."""
    global _CRASH_STREAM
    import faulthandler
    import traceback
    base=os.environ.get('LOCALAPPDATA') or str(Path.home())
    folder=Path(base)/'ForgeBridge'
    try:
        folder.mkdir(parents=True,exist_ok=True)
        stream=(folder/'forgebridge-crash.log').open('a',encoding='utf-8',buffering=1)
    except OSError:
        stream=open(os.devnull,'w')
    stamp=time.strftime('%Y-%m-%d %H:%M:%S')
    stream.write(f'\n===== STP转换器 start {stamp} =====\n')
    _CRASH_STREAM=stream
    faulthandler.enable(file=stream,all_threads=True)
    previous=sys.excepthook
    def hook(kind,value,tb):
        stream.write(f'--- uncaught {stamp} ---\n')
        traceback.print_exception(kind,value,tb,file=stream)
        stream.flush()
        previous(kind,value,tb)
    sys.excepthook=hook
    threading.excepthook=lambda args: hook(args.exc_type,args.exc_value,args.exc_traceback)
    return stream

def main():
    _install_crash_log()
    app=QApplication(sys.argv);apply_theme(app)
    app.setFont(QFont('Microsoft YaHei UI',10));window=Window();window.show();sys.exit(app.exec())

if __name__=='__main__':main()
