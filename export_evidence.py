"""Copy only known, non-secret test artifacts to the local course evidence folder."""
from pathlib import Path
from datetime import datetime
import shutil
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
FILES = ["tests.xml", "counts.json", "catalog.png", "cabinet.png", "submission.png",
         "result.png", "grade.png", "forbidden.png", "analytics.png", "events.png"]


if '-TestsOnly' in sys.argv:
    FILES = ['tests.xml', 'postman.json']


def export():
    parent = ROOT.parent
    target = parent / "evidence" if (parent / "TASK.md").is_file() and (parent / "evidence").is_dir() else LOGS
    if target.is_symlink() or target.is_junction():
        raise RuntimeError("Unexpected evidence directory")
    folder = target / ("run-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir()
    for name in FILES:
        path = LOGS / name
        if path.is_file() and not path.is_symlink():
            shutil.copyfile(path, folder / name)
    lines = ["# Протокол автоматических проверок", "", "Дата запуска по часам Windows — " +
             datetime.now().isoformat(timespec="seconds"), ""]
    if (folder / "tests.xml").is_file():
        cases = list(ET.parse(folder / "tests.xml").iter("testcase"))
        entries = []
        passed = 0
        for test in cases:
            status = "пройден"
            if test.find("skipped") is not None:
                status = "пропуск"
            elif test.find("failure") is not None or test.find("error") is not None:
                status = "ошибка"
            else:
                passed += 1
            entries.append(f"|{test.get('name')}|{status}|{test.get('time')}|")
        lines.extend([f"Пройдено {passed} из {len(cases)}.", "", "|Тест|Статус|Время, с|",
                      "|---|---|---|", *entries])
    else:
        lines.append("Нет XML этого запуска.")
    lines.extend(["", "Дополнительные материалы запуска", ""])
    lines.extend("- " + name for name in FILES[1:] if (folder / name).exists())
    (folder / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    print("Evidence:", folder)


if __name__ == "__main__":
    export()
