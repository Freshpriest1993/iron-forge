from PySide6.QtWidgets import QApplication
from ironforge.desktop_view import mark
from PIL import Image
from io import BytesIO
from PySide6.QtCore import QBuffer, QIODevice
app=QApplication(['icon','-platform','offscreen'])
buf=QBuffer()
buf.open(QIODevice.WriteOnly)
assert mark().save(buf,'PNG')
Image.open(BytesIO(bytes(buf.data()))).save('packaging/ROTWORKS.ico',sizes=[(s,s) for s in (16,20,24,32,40,48,64,128,256)])
