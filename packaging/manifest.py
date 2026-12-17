from pathlib import Path
base = Path(".work/win16/dist/ROTWORKS")
assert (base / "ROTWORKS.exe").is_file()
items = sorted((base / "_internal").rglob("*"), reverse=True)
assert items
with Path("packaging/payload.nsh").open("w", encoding="utf-8") as stream:
    for path in items:
        command = "RMDir" if path.is_dir() else "Delete"
        print(f'{command} "$INSTDIR\\{path.relative_to(base)}"', file=stream)
    print('RMDir "$INSTDIR\\_internal"', file=stream)
