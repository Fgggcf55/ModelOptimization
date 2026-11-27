"""A checkable assembly tree. Selection always names occurrences in the scene."""
from PySide6.QtCore import QItemSelectionModel, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem

MODE_NAMES = {'triangles':'三角', 'quads_triangles':'四边+三角', 'ngons':'多边'}


def part_icon(group, state='original'):
    pix = QPixmap(20, 20)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    if group:
        painter.setPen(QPen(QColor('#82663d'), 1.3))
        painter.setBrush(QColor('#f1d699'))
        points = [(2,5),(8,5),(10,7),(18,7),(18,16),(2,16)]
        painter.drawPolygon(QPolygonF([QPointF(x,y) for x,y in points]))
    else:
        outline, top, left, right = {
            'original': ('#56675e','#d9dfda','#9daaa3','#c2ccc5'),
            'selected': ('#167244','#80dfa0','#27a660','#4fc57a'),
            'reduced': ('#994911','#ffc080','#de792c','#f49c52'),
        }[state]
        painter.setPen(QPen(QColor(outline), 1.15))
        for color, points in [(top,[(3,6),(10,2),(17,6),(10,10)]),
                              (left,[(3,6),(10,10),(10,18),(3,14)]),
                              (right,[(10,10),(17,6),(17,14),(10,18)])]:
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(x,y) for x,y in points]))
    painter.end()
    return QIcon(pix)


class PartTree(QTreeWidget):
    checkedChanged = Signal()
    focusRequested = Signal()
    member_role = Qt.UserRole + 1

    def __init__(self):
        super().__init__()
        self.setHeaderLabels(['场景节点','已应用设置'])
        self.header().setSectionResizeMode(0,QHeaderView.Stretch)
        self.header().setSectionResizeMode(1,QHeaderView.ResizeToContents)
        self.header().setStretchLastSection(False)
        self.setIndentation(13)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setAccessibleName('可多选的装配场景树')
        self.group_icon, self.mesh_icon = part_icon(True), part_icon(False)
        self.status_icons = {'original': self.mesh_icon, 'selected': part_icon(False, 'selected'),
                             'reduced': part_icon(False, 'reduced')}
        self.geometry_items = {}
        self.project = None
        self.checked_nodes = set()
        self.row_items = {}
        self.members = {}
        self.entries = []
        self.rows = {}
        self.rules = {}
        self.sort_by_faces = False
        self._spec = None
        self._built_order = None
        self._filter = ''
        self.itemChanged.connect(self._check_item)

    def set_parts(self, key, rows, rules):
        self.blockSignals(True)
        try:
            self.rows = {r['id']:r for r in rows}
            self.rules = rules
            self._spec = (key, rows, rules)
            needs_build = (self.project != key or self._order_signature(rows) != self._built_order)
            if needs_build:
                self._populate(key, rows)
            self._refresh()
        finally:
            self.blockSignals(False)
        self.checkedChanged.emit()

    def _order_signature(self, rows):
        """Identity of the row order; sorting by faces depends on the rules."""
        if not self.sort_by_faces:
            return ('natural', tuple(r['id'] for r in rows))
        return ('faces', tuple(r['id'] for r in self._order(rows)))

    def _order(self, rows):
        """Converted parts first (largest face count first), then the rest."""
        if not self.sort_by_faces:
            return list(rows)
        by_parent = {}
        for row in rows:
            by_parent.setdefault(row['parent'], []).append(row)
        branches = {row['parent'] for row in rows if row['parent'] is not None}

        def key(row):
            # Subassemblies stay on top so the hierarchy keeps its shape.
            container = 0 if row['id'] in branches else 1
            converted = 0 if str(row['id']) in self.rules else 1
            # Converted parts sort by their applied triangle count; parts that
            # were never converted only have a CAD face count to sort on.
            faces = int(row.get('triangles') or 0) if not converted else int(row.get('cad_faces') or 0)
            return (container, converted, -faces, (row.get('name') or '').lower())

        ordered = []
        def walk(parent):
            for row in sorted(by_parent.get(parent, []), key=key):
                ordered.append(row)
                walk(row['id'])
        walk(None)
        return ordered

    def _populate(self, key, rows):
        expanded = {i for i, item in self.row_items.items() if item.isExpanded()}
        self.clear()
        self.project = key
        self.checked_nodes.clear()
        self.row_items = {}
        self.geometry_items = {}
        self.entries = []
        self.members = {r['id']:({r['id']} if r.get('mesh') is not None else set()) for r in rows}
        for row in reversed(rows):
            if row['parent'] is not None:
                self.members[row['parent']].update(self.members[row['id']])
        order = self._order(rows)
        parents = {r['parent'] for r in rows}
        for row in order:
            i = row['id']
            branch = i in parents
            parent = self.row_items.get(row['parent'], self)
            item = self._create_item(parent, i, row['name'], self.members[i], branch)
            self.row_items[i] = item
            if branch and row.get('mesh') is not None:
                self._create_item(item, i, '本节点几何', {i}, False)
        self.expandToDepth(1)
        for i in expanded:
            item = self.row_items.get(i)
            if item is not None:
                item.setExpanded(True)
        self._built_order = self._order_signature(rows)
        self._apply_filter()

    def set_sort_by_faces(self, enabled):
        """Toggle the face-count ordering; keeps checks and the search filter."""
        if enabled == self.sort_by_faces:
            return
        self.sort_by_faces = bool(enabled)
        if self._spec is None:
            return
        key, rows, rules = self._spec
        self.blockSignals(True)
        try:
            self._populate(key, rows)
            self._refresh()
        finally:
            self.blockSignals(False)
        self.checkedChanged.emit()

    def filter(self, text):
        """Show only rows whose name matches, keeping their parents visible."""
        self._filter = (text or '').strip().lower()
        self._apply_filter()

    def _apply_filter(self):
        text = getattr(self, '_filter', '')

        def walk(item, ancestor_match=False):
            match = ancestor_match or (not text) or text in item.text(0).lower()
            child_visible = False
            for index in range(item.childCount()):
                child_visible = walk(item.child(index), match) or child_visible
            visible = match or child_visible
            item.setHidden(not visible)
            if visible and text:
                item.setExpanded(True)
            return visible

        for index in range(self.topLevelItemCount()):
            walk(self.topLevelItem(index))
        if not text:
            self.expandToDepth(1)

    def _create_item(self, parent, i, name, members, branch):
        item = QTreeWidgetItem(parent, [name, ''])
        item.setData(0,Qt.UserRole,i)
        item.setData(0,self.member_role,len(self.entries))
        item.setIcon(0,self.group_icon if branch else self.mesh_icon)
        if members:
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(0,Qt.Unchecked)
        self.entries.append((item,members,branch))
        if not branch and members:
            self.geometry_items[i] = item
        return item

    def _refresh(self):
        selected = self.checked_nodes
        self.headerItem().setText(1, 'CAD / 三角面' if self.sort_by_faces else '已应用设置')
        for item, members, branch in self.entries:
            if not members:
                continue
            intersection = len(selected & members)
            check = Qt.Unchecked if not intersection else Qt.Checked if intersection == len(members) else Qt.PartiallyChecked
            if item.isSelected() != (check == Qt.Checked):
                item.setSelected(check == Qt.Checked)
            if item.checkState(0) != check:
                item.setCheckState(0,check)
            if branch:
                count = sum(str(i) in self.rules for i in members)
                text = f'{count}/{len(members)} 已设' if count else f'{len(members)} 个部件'
            else:
                i = item.data(0,Qt.UserRole)
                r = self.rules.get(str(i))
                row = self.rows[i]
                if self.sort_by_faces:
                    triangles = int(row.get('triangles') or 0)
                    text = (f"{row.get('cad_faces',0):,} / {triangles:,}" if triangles
                            else f"{row.get('cad_faces',0):,} / —")
                else:
                    text = f"{r['ratio']:.0%} · {MODE_NAMES[r['mode']]}" if r else '原样'
                state = 'selected' if i in selected else 'reduced' if row['triangles'] < row.get('source_triangles',row['triangles']) else 'original'
                if item.data(0, Qt.UserRole + 2) != state:
                    item.setIcon(0, self.status_icons[state])
                    item.setData(0, Qt.UserRole + 2, state)
                item.setToolTip(0, f"{row['name']}  ·  节点 {i}\n"
                                f"三角面 {row.get('source_triangles',0):,} → {row.get('triangles',0):,}\n"
                                f"顶点 {row.get('source_vertices',0):,} → {row.get('vertices',0):,}")
                if 'definition' in row and not row.get('variant'):
                    item.setToolTip(0,f"{row['name']} · {row['cad_faces']:,} 个 CAD 曲面")
                if row.get('cad_fallback'):
                    item.setToolTip(0,f"{row['name']}  ·  节点 {i}\n{row['cad_fallback']}")
            if item.text(1) != text:
                item.setText(1,text)
            item.setToolTip(1,text)

    def set_checked(self, nodes):
        valid = {i for i,r in self.rows.items() if r.get('mesh') is not None}
        new = set(nodes) & valid
        if new == self.checked_nodes:
            return
        self.checked_nodes = new
        self.blockSignals(True)
        try:
            self._refresh()
        finally:
            self.blockSignals(False)
        self.checkedChanged.emit()

    def _check_item(self, item, column):
        if column != 0:
            return
        members = self.entries[item.data(0,self.member_role)][1]
        if item.checkState(0) == Qt.Unchecked:
            self.set_checked(self.checked_nodes - members)
        else:
            self.set_checked(self.checked_nodes | members)

    def _toggle(self, item):
        members = self.entries[item.data(0,self.member_role)][1]
        self.set_checked(self.checked_nodes - members if members <= self.checked_nodes else self.checked_nodes | members)

    def pick_occurrence(self, node, mode):
        if node not in self.geometry_items:
            if mode == 'replace':
                self.set_checked([])
            return
        if mode == 'toggle':
            self.set_checked(self.checked_nodes ^ {node})
        elif mode == 'add':
            self.set_checked(self.checked_nodes | {node})
        else:
            self.set_checked({node})
        item = self.geometry_items[node]
        parent = item.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
        self.setCurrentItem(item, 0, QItemSelectionModel.NoUpdate)
        self.scrollToItem(item, QAbstractItemView.EnsureVisible)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if item is not None and event.button() == Qt.LeftButton and pos.x() >= self.visualItemRect(item).left():
            self.setCurrentItem(item,0,QItemSelectionModel.NoUpdate)
            self.setFocus()
            index = self.indexFromItem(item, 0)
            opt = QStyleOptionViewItem()
            self.initViewItemOption(opt)
            self.itemDelegateForIndex(index).initStyleOption(opt, index)
            opt.rect = self.visualRect(index)
            check = self.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, opt, self)
            members = self.entries[item.data(0,self.member_role)][1]
            if event.modifiers() & Qt.ShiftModifier:
                self.set_checked(self.checked_nodes | members)
            elif event.modifiers() & Qt.ControlModifier:
                self._toggle(item)
            elif check.contains(pos) and self.checked_nodes and self.checked_nodes == members:
                # Clicking the box of the only selected row unchecks it; every
                # other plain click replaces the selection (single select).
                self.set_checked(set())
            else:
                self.set_checked(members)
            event.accept()
        elif item is None and event.button() == Qt.LeftButton:
            # Clicking the empty area must not throw away the current checks;
            # Esc and the 清空 button are the explicit ways to clear.
            self.setFocus()
            event.accept()
        else:
            super().mousePressEvent(event)

    def selectionCommand(self, index, event=None):
        # Keyboard navigation moves focus. The checkboxes own membership and
        # paint every checked row through the native selection model.
        return QItemSelectionModel.NoUpdate

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if item is not None and event.button() == Qt.LeftButton and not item.childCount():
            self.set_checked(self.entries[item.data(0,self.member_role)][1])
            self.focusRequested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F and not event.modifiers():
            self.focusRequested.emit()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.set_checked([])
            event.accept()
            return
        if event.matches(QKeySequence.SelectAll):
            self.set_checked(self.rows)
            event.accept()
            return
        if event.key() == Qt.Key_Space and self.currentItem() is not None:
            self._toggle(self.currentItem())
            event.accept()
        else:
            super().keyPressEvent(event)
