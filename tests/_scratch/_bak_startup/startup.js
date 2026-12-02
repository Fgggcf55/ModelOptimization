var gd = moi.geometryDatabase;
try { gd.fileNew(); } catch(e){}
try { gd.open('D:/moi_capture/probe/p1_one.stp'); } catch(e){}
try { var o = gd.getObjects(); gd.deselectAll(); for (var i=0;i<o.length;i++){ o.item(i).selected = true; } gd.fileExport('D:/moi_capture/probe/try_A.obj'); } catch(e){}
try { moi.command.done(); } catch(e){}
