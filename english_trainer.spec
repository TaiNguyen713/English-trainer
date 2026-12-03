# PyInstaller spec — one-file build. Run on the target OS:  pyinstaller english_trainer.spec
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hidden = (collect_submodules("uvicorn") + collect_submodules("backend")
          + ["multipart", "python_multipart", "email.mime.multipart"])
datas = [("frontend", "frontend")] + collect_data_files("docx") + collect_data_files("pypdf")

a = Analysis(["launcher.py"], pathex=["."], datas=datas, hiddenimports=hidden,
             excludes=["pytest", "fpdf", "tkinter", "matplotlib", "IPython"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="EnglishDailyTrainer",
          console=True, upx=False, icon=None)
