"""Copy only known, non-secret test artifacts to the local course evidence folder."""
from pathlib import Path
from datetime import datetime
import shutil
import sys
import json
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
FILES = ["tests.xml", "counts.json", "catalog.png", "cabinet.png", "submission.png",
         "result.png", "grade.png", "forbidden.png", "analytics.png", "events.png"]


if '-TestsOnly' in sys.argv:
    FILES = ['tests.xml', 'local.xml', 'postman.json', 'before.json', 'after.json', 'verified.json']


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
    system = "macOS" if sys.platform == "darwin" else "Windows"
    lines = ["# Протокол автоматических проверок", "", f"Дата запуска по часам {system} — " +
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
    if '-TestsOnly' in sys.argv:
        verified = folder / 'verified.json'
        if verified.is_file():
            lines.extend(["", "Проверка завершена. Порт БД — 127.0.0.1:55432.",
                          "Счётчики и обычные сдачи с оценками совпали до и после перезапуска.",
                          "Newman завершился с кодом 0."])
        else:
            lines.extend(["", "Полный цикл не подтверждён. Проверьте вывод команды."])
        for stage in ('before', 'after'):
            path = folder / (stage + '.json')
            if path.exists():
                state = json.loads(path.read_text(encoding="utf-8"))
                lines.append(f"{stage} — всего {state['total']}, синтетических {state['synthetic']}, "
                             f"остальных {state['regular']}.")
        report = folder / 'postman.json'
        if report.is_file():
            data = json.loads(report.read_text(encoding="utf-8"))
            lines.append(f"Newman — {data['passed']} из {len(data['executions'])}, ошибок {data['failures']}.")
    lines.extend(["", "Дополнительные материалы запуска", ""])
    lines.extend("- " + name for name in FILES[1:] if (folder / name).exists())
    (folder / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    print("Evidence:", folder)


if __name__ == "__main__":
    export()
