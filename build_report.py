"""Build the course-project PDF from the current code and CSV results.

Run with Python after installing the optional ReportLab dependency. The
report uses Times New Roman regular and bold from the user's font directory.
Other font paths can be supplied through the variables documented in README.md.
"""

import csv
import html
import os
import struct
import subprocess
import unittest
from io import BytesIO
from pathlib import Path
from PIL import Image as PILImage, ImageOps
from pypdf import PdfReader

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from channel_lab import corrupt, decode, differences, encode, to_bits


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "Пояснительная_записка_тема_21.pdf"
DEFAULT_FONT_DIR = Path.home() / ".local/share/fonts"
FONT_REGULAR = Path(os.environ.get(
    "CHANNEL_LAB_REPORT_FONT_REGULAR", DEFAULT_FONT_DIR / "Times_New_Roman.ttf"))
FONT_BOLD = Path(os.environ.get(
    "CHANNEL_LAB_REPORT_FONT_BOLD", DEFAULT_FONT_DIR / "Times_New_Roman_Bold.ttf"))
for font_path in (FONT_REGULAR, FONT_BOLD):
    if not font_path.is_file():
        raise FileNotFoundError(f"Times New Roman font file missing: {font_path}")
pdfmetrics.registerFont(TTFont("TimesNewRoman", str(FONT_REGULAR)))
pdfmetrics.registerFont(TTFont("TimesNewRoman-Bold", str(FONT_BOLD)))
pdfmetrics.registerFontFamily("TimesNewRoman", normal="TimesNewRoman",
                              bold="TimesNewRoman-Bold")

BODY = ParagraphStyle("body", fontName="TimesNewRoman", fontSize=14,
                      leading=21, alignment=TA_JUSTIFY, firstLineIndent=24,
                      spaceAfter=9)
PLAIN = ParagraphStyle("plain", parent=BODY, alignment=TA_LEFT,
                       firstLineIndent=0)
HEAD = ParagraphStyle("head", parent=PLAIN, fontName="TimesNewRoman-Bold",
                      fontSize=16, leading=19, spaceAfter=15, spaceBefore=2)
TITLE = ParagraphStyle("title", parent=HEAD, alignment=TA_CENTER)
CENTER = ParagraphStyle("center", parent=PLAIN, alignment=TA_CENTER)
CAPTION = ParagraphStyle("caption", parent=CENTER, fontSize=12, leading=14,
                         spaceBefore=6, spaceAfter=10)
TABLE_CAPTION = ParagraphStyle("table-caption", parent=CAPTION,
                               alignment=TA_LEFT, spaceAfter=5)
CELL = ParagraphStyle("cell", parent=PLAIN, fontSize=14, leading=16,
                      spaceAfter=0)
MATRIX_CELL = ParagraphStyle("matrix-cell", parent=PLAIN, fontSize=10.5,
                             leading=12.5, spaceAfter=0)
SMALL = ParagraphStyle("small", parent=PLAIN, fontSize=12, leading=15,
                       spaceAfter=6)
TOC = ParagraphStyle("toc", parent=PLAIN, fontSize=12, leading=15,
                     spaceAfter=2)


CONTENTS = [
    "Задание на проектирование (проект листа)", "Реферат", "Содержание",
    "Введение и паспорт проекта", "1 Анализ пользователей и аналогов",
    "2 Требования и критерии проверки", "3 Архитектура системы",
    "3.1 Контейнеры и путь данных", "3.2 Процесс доставки сообщения",
    "4 Сценарий обмена сообщениями", "5 Модель сигнала и алгоритмы",
    "6 Протокол", "6.1 Хранилище данных", "7 Реализация и запуск",
    "8 Проверка функций", "9 Исследование помех",
    "10 Измерение полезной скорости",
    "11 Соответствие требованиям и ограничения", "Заключение",
    "Список использованных источников", "Приложение А. Повторение эксперимента",
    "Приложение Б. Матрица соответствия",
    "Приложение Б. Матрица соответствия (продолжение)",
    "Приложение В. Сценарии использования",
]


def previous_layout():
    if not OUTPUT.is_file():
        return 0, {}
    pages = PdfReader(str(OUTPUT)).pages
    found = {CONTENTS[0]: 2, CONTENTS[1]: 3, CONTENTS[2]: 4}
    for number, page in enumerate(pages, 1):
        if number <= 4:
            continue
        lines = [line.strip() for line in page.extract_text().splitlines()]
        for heading in CONTENTS[3:]:
            if heading in lines:
                found[heading] = number
    return len(pages), found


PREVIOUS_PAGE_COUNT, PREVIOUS_CONTENTS = previous_layout()


def p(text, style=BODY):
    return Paragraph(html.escape(text), style)


def rows(path):
    with (ROOT / "results" / path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


TEST_COUNT = unittest.defaultTestLoader.discover(str(ROOT / "tests")).countTestCases()
BURST_COUNT = len(rows("burst_experiment.csv"))
RANDOM_COUNT = len(rows("random_experiment.csv"))
THROUGHPUT_COUNT = len(rows("throughput_trials.csv"))


def table(data, widths, header=True):
    cells = [[p(str(value), CELL) for value in row] for row in data]
    result = Table(cells, colWidths=widths, repeatRows=1 if header else 0,
                   hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.black),
    ]
    result.setStyle(TableStyle(commands))
    return result


def matrix_table(data):
    cells = [[p(str(value), MATRIX_CELL) for value in row] for row in data]
    result = Table(cells, colWidths=[12 * mm, 32 * mm, 39 * mm,
                                    50 * mm, 37 * mm], repeatRows=1,
                   hAlign="LEFT")
    result.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.black),
    ]))
    return result


def graphviz_figure(filename, max_height=190 * mm):
    """Render checked-in DOT to a sharp, page-width diagram for this PDF."""
    source = ROOT / "diagrams" / filename
    png = subprocess.run(["dot", "-Gdpi=180", "-Tpng", str(source)],
                         check=True, capture_output=True).stdout
    monochrome = BytesIO()
    ImageOps.grayscale(PILImage.open(BytesIO(png))).save(monochrome, format="PNG")
    png = monochrome.getvalue()
    width, height = struct.unpack(">II", png[16:24])
    scale = min(170 * mm / width, max_height / height)
    data = BytesIO(png)
    figure = Image(data, width=width * scale, height=height * scale)
    figure.hAlign = "CENTER"
    return figure


def png_figure(filename, max_height=185 * mm):
    """Embed a verified diagram export without changing its aspect ratio."""
    source = ROOT / "diagrams" / filename
    with source.open("rb") as stream:
        header = stream.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG diagram: {source}")
    width, height = struct.unpack(">II", header[16:24])
    scale = min(170 * mm / width, max_height / height)
    monochrome = BytesIO()
    ImageOps.grayscale(PILImage.open(source)).save(monochrome, format="PNG")
    monochrome.seek(0)
    figure = Image(monochrome, width=width * scale, height=height * scale)
    figure.hAlign = "CENTER"
    return figure


def diagram_boxes():
    drawing = Drawing(475, 128)
    labels = ["Клиенты", "Кодер /\nмодель помех", "TCP", "Сервер", "Комната"]
    x_positions = [1, 97, 193, 289, 385]
    for x, label in zip(x_positions, labels):
        drawing.add(Rect(x, 42, 88, 54, strokeColor=colors.black,
                         fillColor=colors.white, strokeWidth=0.8))
        lines = label.split("\n")
        for offset, line in enumerate(lines):
            drawing.add(String(x + 44, 72 - offset * 15, line,
                               fontName="TimesNewRoman", fontSize=11,
                               textAnchor="middle"))
    for x in (89, 185, 281, 377):
        drawing.add(Line(x, 69, x + 8, 69, strokeWidth=0.8))
        drawing.add(Line(x + 8, 69, x + 4, 72, strokeWidth=0.8))
        drawing.add(Line(x + 8, 69, x + 4, 66, strokeWidth=0.8))
    drawing.add(String(238, 17, "Рассылка ответа всем подключённым участникам",
                       fontName="TimesNewRoman", fontSize=11,
                       textAnchor="middle"))
    return drawing


def diagram_sequence():
    drawing = Drawing(475, 210)
    xs = [35, 170, 305, 440]
    names = ["Клиент А", "Сервер", "Очереди", "Клиент Б"]
    for x, name in zip(xs, names):
        drawing.add(String(x, 195, name, fontName="TimesNewRoman-Bold",
                           fontSize=11, textAnchor="middle"))
        drawing.add(Line(x, 180, x, 10, strokeWidth=0.4,
                         strokeDashArray=[3, 3]))
    drawing.add(String(35, 166, "Ввод; кодирование; помеха",
                       fontName="TimesNewRoman", fontSize=9,
                       textAnchor="start"))
    events = [(145, 0, 1, "Кадр: схема, биты"),
              (80, 1, 2, "broadcast: в очередь"),
              (52, 2, 0, "Текст автору"),
              (25, 2, 3, "Текст участнику")]
    for y, src, dst, label in events:
        start, finish = xs[src], xs[dst]
        drawing.add(Line(start, y, finish, y, strokeWidth=0.8))
        direction = -1 if start > finish else 1
        drawing.add(Line(finish, y, finish - 5 * direction, y + 3,
                         strokeWidth=0.8))
        drawing.add(Line(finish, y, finish - 5 * direction, y - 3,
                         strokeWidth=0.8))
        drawing.add(String((start + finish) / 2, y + 4, label,
                           fontName="TimesNewRoman", fontSize=10,
                           textAnchor="middle"))
    # A self-message makes the server-side decoding explicit before broadcast.
    drawing.add(Line(xs[1], 118, xs[1] + 28, 118, strokeWidth=0.8))
    drawing.add(Line(xs[1] + 28, 118, xs[1] + 28, 102, strokeWidth=0.8))
    drawing.add(Line(xs[1] + 28, 102, xs[1], 102, strokeWidth=0.8))
    drawing.add(Line(xs[1], 102, xs[1] + 5, 105, strokeWidth=0.8))
    drawing.add(Line(xs[1], 102, xs[1] + 5, 99, strokeWidth=0.8))
    drawing.add(String(xs[1] + 34, 120, "Декодировать", 
                       fontName="TimesNewRoman", fontSize=10))
    return drawing


def bars(items, max_value, title, compact=False):
    drawing = Drawing(475, 115 if compact else 155)
    drawing.add(String(3, 103 if compact else 142, title,
                       fontName="TimesNewRoman-Bold",
                       fontSize=11))
    for index, (label, value) in enumerate(items):
        y = (75 - index * 27) if compact else (106 - index * 34)
        drawing.add(String(3, y + 5, label, fontName="TimesNewRoman",
                           fontSize=11))
        length = 225 * value / max_value if max_value else 0
        drawing.add(Rect(157, y, length, 14 if compact else 18,
                         fillColor=colors.HexColor("#777777"),
                         strokeColor=colors.black, strokeWidth=0.4))
        drawing.add(String(390, y + 5, f"{value:.3f}".replace(".", ","),
                           fontName="TimesNewRoman", fontSize=11))
    return drawing


def page_footer(canvas, document):
    if document.page > 1:
        canvas.saveState()
        canvas.setFont("TimesNewRoman", 12)
        canvas.drawCentredString(A4[0] / 2, 13 * mm, str(document.page))
        canvas.restoreState()


story = []


def add(*flowables):
    story.extend(flowables)


def section(title):
    add(p(title, HEAD))


def next_page():
    add(PageBreak())


# 1. Title.
add(Spacer(1, 8 * mm),
    p("ЯРОСЛАВСКИЙ ГОСУДАРСТВЕННЫЙ ТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ", CENTER),
    p("Кафедра: _______________________________________________", CENTER),
    Spacer(1, 45 * mm),
    p("МЕЖДИСЦИПЛИНАРНЫЙ КУРСОВОЙ ПРОЕКТ", CENTER),
    Spacer(1, 12 * mm),
    p("ПЕРЕДАЧА ЦИФРОВЫХ СООБЩЕНИЙ ПО КАНАЛУ С ПОМЕХАМИ", TITLE),
    p("Пояснительная записка к курсовому проекту по дисциплине «Цифровые системы и технологии»", CENTER),
    Spacer(1, 24 * mm),
    p("Выполнили: Дунаев Игорь Максимович; Чесноков Никита Александрович", PLAIN),
    p("Группа: _______________    Шифр работы: _______________", PLAIN),
    Spacer(1, 6 * mm),
    p("Руководитель: _________________________________________", PLAIN),
    Spacer(1, 30 * mm), p("Ярославль 2026", CENTER))
next_page()

# 2. Draft assignment sheet: no approval or signatures are implied.
section("Задание на проектирование (проект листа)")
add(p("Ниже приведён проект задания для включения в комплект МДКП. Он составлен по имеющимся материалам, но не содержит подписи преподавателя и не означает утверждения темы или терминального формата."),
    p("Предлагаемая тема: «Передача цифровых сообщений по каналу с помехами». Дисциплина: «Цифровые системы и технологии». Авторы: Дунаев Игорь Максимович; Чесноков Никита Александрович."),
    p("Цель: разработать терминальный прототип общего TCP-чата с управляемой моделью битовых помех и проверить влияние тройного повторения и перемежения на результат передачи."),
    p("Исходные данные: учебные требования МДКП, формулировка темы 21, код проекта channel-lab и результаты локальных опытов. Предполагаемые результаты: ТЗ, архитектурные и информационная модели, исходный код, локальные тесты, CSV, пояснительная записка, демонстрация и презентация."),
    p("Планируемые проверки: локальный обмен между двумя клиентами, приглашение, TLS на локальном тестовом терминаторе, SQLite-история после перезапуска, сравнение трёх схем и четырёх моделей помех. Внешний Tailscale Funnel проверяется отдельно после входа пользователя в сервис."),
    Spacer(1, 8 * mm),
    p("Дата выдачи задания: ____________________", PLAIN),
    p("Срок сдачи: ____________________________", PLAIN),
    p("Руководитель и подпись: _________________________________________", PLAIN),
    p("Согласование темы и CLI-формата: ________________________________", PLAIN))
next_page()

# 3. Abstract.
section("Реферат")
add(p(f"Пояснительная записка: {PREVIOUS_PAGE_COUNT or 26} с., 6 рисунков, 10 таблиц, 8 источников."),
    p("Ключевые слова: ЦИФРОВОЙ КАНАЛ, БИТОВАЯ ОШИБКА, ТРОЙНОЕ ПОВТОРЕНИЕ, ПЕРЕМЕЖЕНИЕ, ПОМЕХА, TCP, ДЕКОДИРОВАНИЕ, ПОЛЕЗНАЯ СКОРОСТЬ.", PLAIN),
    p("Объект исследования - цифровые текстовые сообщения в канале с программно моделируемыми битовыми искажениями. Цель работы - создать сетевой групповой чат и сравнить передачу без защиты, с тройным повторением и с перемежением по ошибкам, избыточности и полезной скорости."),
    p("Методы: представление текста в UTF-8, двухуровневый сигнал -1/+1, детерминированные, серийные и случайные инверсии, декодирование по большинству. Проведены 41 253 модельных опыта без сети и 180 передач через локальный TCP. Программа использует стандартную библиотеку Python. Периодическое искажение каждого четвёртого бита полностью исправляется обычным повторением. Восьмибитную серию исправляет перемежение, но оно не помогает при периоде помехи четыре из-за совпадения позиций копий."),
    p("Практический результат - воспроизводимый учебный прототип с сервером, двумя и более клиентами, необязательной SQLite-историей, кодом приглашения, возможностью TLS-подключения через внешний туннель и CSV с результатами опытов. Область применения - учебная демонстрация влияния помех и методов кодирования. Внешний доступ через Tailscale Funnel на момент сборки записки ещё не проверен."))
next_page()

# 4. Contents.
section("Содержание")
for heading in CONTENTS:
    page_number = PREVIOUS_CONTENTS.get(heading, "—")
    add(p(f"{heading} ........................ {page_number}", TOC))
add(Spacer(1, 9 * mm), p("Реквизиты кафедры, группы и шифра оставлены незаполненными: подтверждённых данных нет. Фактический вклад двух авторов должны указать сами авторы.", SMALL))
next_page()

# 4. Passport.
section("Введение и паспорт проекта")
add(p("Тема 21 предусматривает полный цикл передачи цифрового сообщения: подготовку, кодирование, формирование сигнала, внесение помех и восстановление. Практическая проблема состоит в необходимости показать это на работающем сетевом приложении и отделить учебную модель ошибки от механизмов TCP. Для наглядности выбран реальный TCP-обмен между клиентами и сервером. Помехи создаются программно до передачи, поскольку TCP самостоятельно контролирует целостность пакетов."),
    p("Цель - реализовать воспроизводимый учебный прототип, в котором можно общаться в общем чате и измерять, как разные методы кодирования ведут себя при нескольких типах помех. Задачи: определить пользователей и требования, построить модели взаимодействия и данных, реализовать сервер и клиентов, сравнить схемы на контролируемых помехах и проверить основные сценарии."),
    p("Таблица 1 - Паспорт проекта", TABLE_CAPTION),
    table([
        ["Поле", "Содержание"],
        ["Проблема", "Искажение битов нарушает читаемость сообщений."],
        ["Пользователи", "Участники чата, студенты-исследователи, преподаватель."],
        ["Сценарии", "Подключение, обмен сообщениями, одиночная передача и серии опытов."],
        ["Платформа", "Консольное приложение Python 3.10+; TCP-сервер и клиенты."],
        ["Хранение", "По умолчанию оперативная память; по выбору SQLite для истории; CSV для опытов."],
        ["Границы", "1–8192 байт UTF-8; до 64 TCP-соединений; модельный канал; локальная скорость."],
    ], [38 * mm, 132 * mm]),
    Spacer(1, 7 * mm),
    p("Объект исследования - передача текстовых сообщений объёмом от 1 до 8192 байт UTF-8. Предмет - влияние схемы кодирования на результат при модельных битовых искажениях. В границы входят один общий чат с пределом 64 открытых TCP-соединений, необязательная история SQLite и измерения на loopback; в них не входят физический канал, учётные записи и подтверждённый внешний доступ. Тема и терминальный формат требуют согласования с преподавателем: такого подтверждения в исходных данных нет."))
next_page()

# 5. User analysis.
section("1 Анализ пользователей и аналогов")
add(p("Потребности ниже являются проектными гипотезами, выведенными из выбранного сценария. Интервью, опросов и измерения спроса не проводилось; подтверждать гипотезы следует пользовательской демонстрацией и обратной связью после неё."),
    p("Участнику чата предполагается важно быстро подключиться по адресу и коду, отправить сообщение и увидеть ответ без настройки своего роутера. Владельцу сервера - запустить и остановить общий чат одной короткой последовательностью и знать, опубликован ли он. Студенту-исследователю - воспроизвести одинаковую помеху при разных схемах и получить числа ошибок. Преподавателю - проследить связь требования, модели, кода и результата теста."),
    p("Таблица 2 - Сопоставление аналогов и учебного прототипа", TABLE_CAPTION),
    table([
        ["Решение", "Подтверждённая возможность", "Отношение к задаче"],
        ["WeeChat", "Терминальный IRC-клиент с поддержкой нескольких серверов и удалённых интерфейсов [6].", "Подтверждает существование терминального способа общения; спрос на него этим сравнением не измерен."],
        ["Matrix", "Открытый децентрализованный протокол и сеть для обмена сообщениями [7].", "Решает более широкую задачу общения и федерации; для опыта с кодированием выбран меньший прототип."],
        ["channel-lab", "Один TCP-сервер, общий чат, модели ошибок, повторение и локальные измерения.", "Даёт контролируемую демонстрацию темы 21; не конкурирует с полноценными мессенджерами."],
    ], [31 * mm, 71 * mm, 68 * mm]),
    Spacer(1, 5 * mm),
    p("Сравнение ограничено функциями, описанными на официальных сайтах аналогов. Оно не доказывает рыночный спрос и не содержит результатов использования этих продуктов студентами. Ценность выбранного решения - малый, объяснимый код и воспроизводимый эксперимент поверх реального TCP."))
next_page()

# 6. Requirements.
section("2 Требования и критерии проверки")
add(p("Содержание темы и общие требования МДКП преобразованы в проверяемые требования. Исследовательская часть сравнивает три схемы при одинаковом исходном сообщении и параметрах помех."),
    p("Таблица 3 - Группы требований проекта", TABLE_CAPTION),
    table([
        ["ID в ТЗ", "Группа", "Критерий"],
        ["F01–F03", "Биты, кодирование и модельные помехи", "Контрольное сообщение и повторяемые опыты"],
        ["F04–F06", "TCP, общий чат, закрытый вход", "Два клиента; отказ по неверному коду"],
        ["F07–F09", "SQLite-история, показатели и CSV", "Перезапуск сервера; сверка результатов"],
        ["F10–F11", "TLS/Funnel и диагностика", "Локальная TLS-проверка; doctor"],
        ["Q01–Q03", "Установка, устойчивость, очереди", "Чистая установка; ошибки; медленный клиент"],
        ["Q04–Q06", "TLS, воспроизводимость, терминальный UX", "Локальная TLS-проверка; CSV; быстрый старт"],
    ], [26 * mm, 69 * mm, 75 * mm]),
    Spacer(1, 7 * mm),
    p("Полная матрица F01–F11 и Q01–Q06 приведена в приложении Б. Проверяемые пределы: сообщение 1–8192 байт UTF-8, до 64 открытых TCP-соединений, имя 1–32 символа и очередь 32 события на клиента. Исследовательские критерии: отдельно измерить число и долю ошибок канала и после декодирования, долю полностью восстановленных сообщений, трёхкратную избыточность защищённых схем и полезную скорость. Для серийной помехи требуется показать границу обычного повторения и выигрыш перемежения. Публичное подключение из другой сети пока не проверено."))
next_page()

# 6. Architecture.
section("3 Архитектура системы")
add(p("Каждый клиент принимает ввод, преобразует текст в биты, кодирует его и применяет модель помех. Кадр уходит через TCP на сервер. Сервер декодирует сообщение и передаёт событие в общую комнату. Комната ставит событие в отдельную ограниченную очередь каждому участнику; медленный получатель не удерживает рассылку остальным."),
    graphviz_figure("c4_context.dot", max_height=102 * mm),
    p("Рисунок 1 - Контекст системы по C4", CAPTION),
    p("Контекстная модель отделяет пользователей от внешнего сервиса Tailscale. Для локального опыта Tailscale не нужен; внешний маршрут показан как проектное решение, не как проверенный результат."),
    p("Транспорт и модель канала разделены. Ошибки создаются до отправки; настоящий TCP-канал передаёт уже искажённую битовую строку. Эксперимент может выполняться без открытого чата через команду одиночной отправки. Сервер ограничивает число одновременных подключений 64, размер одного JSON-кадра - 1 000 000 байт, а очередь участника - 32 события."),
    p("Для доступа из интернета предусмотрен Tailscale Funnel как внешний TLS-терминатор, перенаправляющий соединение на локальный порт сервера. Это дополнительный режим развёртывания; логика кодирования и чата от него не зависит. На дату составления записки действующий внешний адрес ещё не проверен."))
next_page()

section("3.1 Контейнеры и путь данных")
add(graphviz_figure("c4_container.dot"),
    p("Рисунок 2 - Контейнеры системы по C4", CAPTION),
    p("Контейнерная модель фиксирует CLI-клиент, TCP-сервер, отдельные скрипты эксперимента и необязательное хранилище SQLite. Клиент кодирует и искажает биты; в режиме send он сравнивает результат с исходными битами. Скрипты, используя те же функции, считают обе BER, долю восстановленных сообщений и избыточность и записывают CSV. Сервер не располагает оригиналом сообщения: он декодирует принятые биты и рассылает текст, не вычисляя статистику ошибок."),
    p("Локальный путь идёт через обычное TCP-соединение. Для внешнего подключения клиент проверяет сертификат TLS публичного адреса Funnel; Tailscale передаёт кадры по loopback на сервер. История создаётся только с параметром --history-db. Поэтому на защите работу с данными следует показать отдельным запуском с этим параметром."))
next_page()

section("3.2 Процесс доставки сообщения")
add(p("BPMN-модель отражает успешный путь одного сообщения: участник вводит текст, клиент кодирует биты и моделирует помеху, сервер декодирует кадр и помещает событие в очередь общей комнаты, после чего подключённые клиенты получают восстановленный текст. Отказ во входе и повреждённый кадр обрабатываются отдельно и на этой укрупнённой схеме не изображены."),
    png_figure("message_delivery.png"),
    p("Рисунок 3 - Процесс доставки сообщения в нотации BPMN", CAPTION),
    p("Схема описывает поведение уже реализованного локального чата. Публикация сервера через Tailscale Funnel остаётся отдельным этапом развертывания и не считается проверенной этим процессом."))
next_page()

# 7. Sequence.
section("4 Сценарий обмена сообщениями")
add(p("Сначала клиент отправляет имя и, если сервер закрыт, код приглашения. Сервер подтверждает вход и включает участника в комнату. Каждый новый кадр содержит выбранную схему и битовую строку после модельной помехи. Сервер восстанавливает текст, проверяет его и отправляет событие всем клиентам, включая отправителя. Исходные биты известны отправителю, поэтому статистику сравнения с оригиналом сервер не вычисляет."),
    diagram_sequence(),
    p("Рисунок 4 - Последовательность доставки сообщения", CAPTION),
    p("Подтверждение входа и сообщения поступают через очередь в порядке добавления. При неверном битовом потоке участник получает сообщение об ошибке и соединение закрывается. При разрыве связи остальные участники продолжают работу. Текст с управляющими символами отвергается, чтобы полученное сообщение не управляло терминалом."),
    p("Приглашение передаётся только если сервер запущен с соответствующим параметром. Код создаётся заново при каждом запуске и сравнивается без раннего завершения по первому несовпавшему символу. Для внешнего адреса клиент проверяет сертификат TLS."))
next_page()

# 8. Channel model.
section("5 Модель сигнала и алгоритмы")
add(p("Пусть исходная строка UTF-8 содержит N битов. В режиме none длина канала равна N. Режим repeat3 заменяет каждый бит x тройкой xxx. Режим repeat3-interleaved делит поток на байты и передаёт по три копии каждого байта. Оба защищённых режима передают 3N битов и имеют кодовую скорость 1/3."),
    p("Кодированная последовательность превращается в идеальный двухуровневый сигнал: 0 соответствует -1, 1 соответствует +1. Алфавит символов равен {-1, +1}; длительность одного символа T = 1 условная единица, длительность сообщения равна числу передаваемых символов, умноженному на T. Частота дискретизации неприменима, так как непрерывный сигнал не строится. Модельная помеха меняет знак выбранных символов, после чего по знаку вновь определяется бит. Реальные амплитуды, частоты и модуляция радиосигнала не моделируются."),
    p("Для периода четыре инвертируются позиции 4, 8, 12 и далее. Для серии задаются начальная позиция и длина. Случайный режим инвертирует каждый символ независимо с вероятностью p при фиксированном зерне генератора. Канал без помех оставляет уровни без изменений."),
    p("Обычное повторение исправляет одну ошибку в каждой тройке и ошибается при двух или трёх повреждениях одной тройки. Перемежение на ширину восемь разносит копии одного бита на восемь позиций и исправляет любую серию до восьми соседних символов. Однако расстояние восемь кратно четырём: регулярная помеха затрагивает одинаковые позиции всех копий и не исправляется."),
    p("Пусть N - число исходных битов, C - число передаваемых кодированных битов. Число ошибок канала Eкан сравнивает кодированный и искажённый потоки, BERкан = Eкан/C. Число ошибок результата Eрез сравнивает исходный и декодированный потоки, BERрез = Eрез/N. Полное восстановление означает Eрез = 0; его доля равна числу таких опытов, делённому на общее число опытов. Избыточность k = C/N равна 1 или 3, кодовая скорость R = N/C равна 1 или 1/3. Для текстов разной длины групповые BER считают по суммам ошибок и битов. Все операции линейны по числу битов сообщения."))
next_page()

# 9. Protocol and storage.
section("6 Протокол")
add(p("Каждый сетевой кадр начинается с четырёхбайтовой длины в сетевом порядке байтов. Далее следует JSON в UTF-8. Команда одиночной отправки передаёт схему и повреждённые биты; ответ содержит восстановленный текст и биты. В чате первый кадр содержит тип join и имя, последующие - тип chat, схему и биты."),
    p("Таблица 4 - Основные поля сетевого протокола", TABLE_CAPTION),
    table([
        ["Поле", "Тип", "Назначение"],
        ["type", "join / chat / message / notice / error", "Тип кадра чата"],
        ["name", "строка", "Имя участника"],
        ["scheme", "none / repeat3 / repeat3-interleaved", "Способ декодирования"],
        ["bits", "строка из 0 и 1", "Данные после модельной помехи"],
        ["invite", "строка", "Код доступа на закрытом сервере"],
        ["message", "строка UTF-8", "Восстановленный текст"],
    ], [31 * mm, 64 * mm, 75 * mm]),
    Spacer(1, 7 * mm),
    p("Сервер не получает исходную битовую строку: она остаётся у клиента. При одиночной передаче клиент сравнивает восстановленные биты ответа с исходными и выводит число и BER ошибок канала и результата, признак полного восстановления, избыточность и кодовую скорость. В групповом чате сервер рассылает восстановленный текст и выбранную схему, а клиент-отправитель локально печатает число и BER внесённых моделью ошибок. C4-схема отмечает эти места вычисления статистики; экспериментальные скрипты сохраняют обе BER и долю полных восстановлений в CSV."))
next_page()

section("6.1 Хранилище данных")
add(p("Список активных участников хранится в оперативной памяти. Для необязательной истории выбран SQLite: один сервер работает с локальным файлом без отдельной службы. Это реляционное хранилище достаточно для операций добавления принятого сообщения и чтения последних 20. NoSQL-хранилище не даёт преимущества для одной таблицы и небольшого объёма."),
    p("Таблица messages содержит id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT NOT NULL, message TEXT NOT NULL, scheme TEXT NOT NULL и created_at TEXT NOT NULL. Время создаётся выражением strftime в UTC. Схема кодирования и имя проверяются кодом приложения; отдельного ограничения CHECK в базе нет. Имя не является внешним ключом: учётных записей в прототипе нет."),
    p("После успешного декодирования сервер выполняет INSERT с параметрами для отправителя, текста и схемы. При входе нового участника запрос SELECT ... ORDER BY id DESC LIMIT 20 берёт последние сообщения, которые клиент показывает в хронологическом порядке. Повторное подключение не создаёт копий старых сообщений. Файл базы создаётся только при запуске с --history-db; локальный тест проверяет чтение после перезапуска."),
    p("Модель одной сущности дана в diagrams/data_model.puml. Единственный кандидатный ключ - id; он определяет sender, message, scheme и created_at. Частичных и транзитивных зависимостей неключевых полей нет, поэтому схема соответствует третьей нормальной форме. Связей между таблицами и внешних ключей в этой модели нет: добавлять таблицу пользователей или комнат лишь ради диаграммы не требуется. Данные измерений хранятся отдельно в CSV."))
next_page()

# 10. Implementation.
section("7 Реализация и запуск")
add(p("Прототип реализован в channel_lab.py с использованием стандартной библиотеки Python и работает только в терминале. Команда channel-lab предоставляет действия server - запуск сервера, connect - общий чат, send - одиночная передача, doctor - проверка состояния и funnel - публикация через Tailscale. Для учебного опыта достаточно одного компьютера и трёх терминалов: сервер и два клиента."),
    p("Порядок локальной демонстрации:", PLAIN),
    p("1. В терминале сервера: channel-lab server", PLAIN),
    p("2. В двух других терминалах: channel-lab connect 127.0.0.1 --name Игорь и channel-lab connect 127.0.0.1 --name Никита", PLAIN),
    p("3. Для сравнения ошибок: channel-lab send \"Привет\" --scheme repeat3 и channel-lab send \"Привет\" --scheme none", PLAIN),
    p("4. Для серии ошибок: channel-lab send \"Привет\" --scheme repeat3-interleaved --noise burst --burst-start 1 --burst-length 8", PLAIN),
    Spacer(1, 4 * mm),
    p("Для сохранения истории запустите сервер с параметром --history-db history.sqlite3. Без него переписка не записывается. Локальный файл базы не следует публиковать вместе с кодом проекта.", PLAIN),
    p("Для подключения знакомых из другой сети выполните channel-lab server --invite, затем в отдельном терминале channel-lab funnel. Помощник проверяет вход в Tailscale, принадлежность локального порта этому проекту и обязательность кода приглашения; затем запускает TLS-терминируемый TCP-туннель на внешнем порту 443. Публичный адрес действителен только после подтверждения Tailscale строкой Available on the internet. Друг использует DNS-имя, порт 443, флаги --tls и --invite. TLS защищает публичное соединение до Funnel; локальный участок до сервера идёт по 127.0.0.1. Пароль и ссылку входа публиковать нельзя. Внешний тест требует завершённого входа пользователя в Tailscale."),
    p("Консоль показывает подтверждение подключения и все входящие сообщения. После команды /quit клиент закрывает соединение. Исходный код и пошаговые команды находятся в README.md."))
next_page()

# 11. Testing.
section("8 Проверка функций")
add(p("Проверка выполнена отдельными автоматическими тестами. Они запускают реальный TCP-сервер, подключают клиентов, проверяют сообщение на русском языке, код приглашения, подтверждение ошибок и поведение при разрыве. TLS-клиент проверен через локальный сервер с тестовым сертификатом. Таблица различает ожидаемый и наблюдаемый исход; это не результаты пользовательского тестирования."),
    p("Таблица 5 - Контрольные проверки", TABLE_CAPTION),
    table([
        ["Сценарий", "Ожидалось", "Фактически в локальном тесте"],
        ["Два клиента и общий чат", "Оба видят «Привет»; после выхода одного другой продолжает", "Оба получили текст; второй продолжил чат"],
        ["Вход без кода", "Отказ закрытого сервера", "Получен error"],
        ["Неверный поток; текст >8192 байт", "Отказ без рассылки", "Получен error; 8193 байта отклонены"],
        ["Обрыв сервера", "Клиент выходит из ожидания", "Процесс завершился"],
        ["64/65 и медленный получатель", "65-е соединение и переполненная очередь отклоняются; остальные работают", "Локальные тесты пройдены"],
        ["TLS и сертификат", "Проверка имени; передача", "Тестовый адрес принят; неверный отвергнут"],
        ["Серия из 8 ошибок", "Перемежение восстановит", "Исходные биты восстановлены"],
        ["История SQLite", "Запись после перезапуска", "Сообщение прочитано из БД"],
        ["Помощник Funnel", "Отказ при условиях риска", "Отказ для открытого чата и NeedsLogin"],
    ], [45 * mm, 58 * mm, 67 * mm]),
    Spacer(1, 7 * mm),
    p(f"Команда python3 -m unittest discover -s tests -v завершилась без ошибок; пройдено тестов: {TEST_COUNT}. Внешняя проверка Funnel и подключение из другой сети не включены в этот результат. Ветвь запуска Funnel на Windows проверена имитационным тестом; реальный компьютер с Windows ещё не испытан."))
next_page()

# 12. Error experiments.
section("9 Исследование помех")
source = to_bits("Привет")


def result_errors(scheme, noise):
    coded = encode(source, scheme)
    damaged = corrupt(coded, noise, burst_start=1, burst_length=8)
    return differences(source, decode(damaged, scheme))


periodic = [("Без защиты", result_errors("none", "every-fourth") / len(source)),
            ("Повторение", result_errors("repeat3", "every-fourth") / len(source)),
            ("Перемежение", result_errors("repeat3-interleaved", "every-fourth") / len(source))]
random_p01 = {item["scheme"]: item for item in rows("random_summary.csv")
              if float(item["flip_probability"]) == 0.1}
add(p("Контрольное сообщение «Привет» имеет 96 исходных битов. Периодическая модель изменяет каждый четвёртый передаваемый символ. При обычном повторении в каждой тройке возникает не более одной ошибки, поэтому исходный текст полностью восстанавливается. Перемежение шириной восемь при этой помехе ухудшает результат из-за совпадения периодов."),
    p("Таблица 6 - Ошибки для контрольного сообщения", TABLE_CAPTION),
    table([
        ["Схема", "Период 4: ошибок", "Серия 8 с позиции 1: ошибок", "Коэфф. k"],
        ["none", f"{result_errors('none', 'every-fourth')} из {len(source)}", f"{result_errors('none', 'burst')} из {len(source)}", "1"],
        ["repeat3", f"{result_errors('repeat3', 'every-fourth')} из {len(source)}", f"{result_errors('repeat3', 'burst')} из {len(source)}", "3"],
        ["repeat3-interleaved", f"{result_errors('repeat3-interleaved', 'every-fourth')} из {len(source)}", f"{result_errors('repeat3-interleaved', 'burst')} из {len(source)}", "3"],
    ], [54 * mm, 42 * mm, 52 * mm, 22 * mm]),
    bars(periodic, 0.25, "BER после декодирования: периодическая помеха"),
    p("Рисунок 5 - Доля битовых ошибок при периоде четыре", CAPTION),
    p(f"Отдельно без сети выполнены {BURST_COUNT} опыта с сериями восьми длин во всех допустимых положениях и {RANDOM_COUNT} случайных опытов: 3 текста разных длин, 4 вероятности p = 0; 0,05; 0,10; 0,20, 3 схемы и по 1000 зерен. Для каждого опыта сохранены Eкан, BERкан, Eрез, BERрез, признак полного восстановления и k. Таблица ниже показывает p = 0,10; каждый её ряд объединяет 3000 запусков. BER рассчитана по суммам ошибок и длин потоков."),
    PageBreak(),
    p("Таблица 7 - Ошибки, полное восстановление и объём при случайной помехе", TABLE_CAPTION),
    table([
        ["Схема", "Канал: E/C (BER)", "После декодирования: E/N (BER); полностью; k"],
        *[[label,
           f"{random_p01[scheme]['total_channel_errors']}/{random_p01[scheme]['total_channel_bits']} ({random_p01[scheme]['channel_ber']})",
           f"{random_p01[scheme]['total_result_errors']}/{random_p01[scheme]['total_source_bits']} ({random_p01[scheme]['result_ber']}); {random_p01[scheme]['fully_restored_count']}/3000; {random_p01[scheme]['redundancy_factor']}x"]
          for scheme, label in (("none", "Без защиты"),
                                ("repeat3", "Повторение"),
                                ("repeat3-interleaved", "Перемежение"))],
    ], [37 * mm, 60 * mm, 73 * mm]),
    p("Обе защищённые схемы снижают BER результата ценой передачи втрое большего числа битов. Небольшая разница между ними в этих запусках не доказывает преимущество перемежения при случайной помехе; его сильная сторона показана отдельно для серий."))
next_page()

# 13. Throughput.
section("10 Измерение полезной скорости")
throughput = rows("throughput_summary.csv")
labels = {"none": "Без защиты", "repeat3": "Повторение",
          "repeat3-interleaved": "Перемежение"}
noise_labels = {"none": "без помех", "every-fourth": "период 4",
                "burst": "серия 8"}
speed_rows = [["Схема", "Помеха", "Медиана, мс", "Безошибочная скорость, Мбит/с"]]
for item in throughput:
    speed_rows.append([labels[item["scheme"]], noise_labels[item["noise"]],
                       item["median_elapsed_ms"].replace(".", ","),
                       f"{float(item['median_error_free_payload_goodput_bps']) / 1_000_000:.2f}".replace(".", ",")])
add(p(f"Проведено {THROUGHPUT_COUNT} реальных локальных TCP-передач: 20 повторов для каждого из девяти сочетаний схемы и помехи. Время отсчитывается от начала кодирования до получения ответа, включая создание соединения, модель канала, декодирование и накладные расходы Python. Для безошибочной полезной скорости сообщение засчитывается целиком только при нуле ошибок."),
    p("Таблица 8 - Скорость полного обмена на данном компьютере", TABLE_CAPTION),
    table(speed_rows, [49 * mm, 35 * mm, 31 * mm, 55 * mm]),
    Spacer(1, 5 * mm),
    bars([(labels[item["scheme"]], float(item["median_error_free_payload_goodput_bps"]) / 1_000_000)
          for item in throughput if item["noise"] == "burst"],
         2.0, "Безошибочная полезная скорость при серии, Мбит/с", compact=True),
    p("Рисунок 6 - Полезная скорость при восьми соседних ошибках", CAPTION),
    p(f"Измерения получены через loopback на {throughput[0]['platform']} ({throughput[0]['machine']}), Python {throughput[0]['python']}. Они показывают стоимость кодирования и обработки протокола на этом компьютере, но не характеризуют домашний интернет или Tailscale Funnel. Полезная скорость равна нулю, если ни одно сообщение не восстановилось полностью. Исходные времена доступны в results/throughput_trials.csv."))
next_page()

# 14. Traceability and limitations.
section("11 Соответствие требованиям и ограничения")
add(p("Тема 21 требует подготовки сообщения, кодирования, формирования сигнала, внесения помех, восстановления и просмотра результата. Все эти стадии выделены в реализации. Режимы none, repeat3 и repeat3-interleaved позволяют сравнить частоту ошибок, избыточность и полезную скорость. Периодические, случайные и серийные ошибки демонстрируют как выигрыш, так и пределы выбранной схемы."),
    p("Рекомендации МДКП требуют паспорта, требований, модели архитектуры, хранилища, работающего прототипа и проверки. Паспорт, ТЗ, код, тесты и диаграммы находятся в комплекте проекта; архив можно передать без публикации на GitHub. Хранилище спроектировано как необязательная локальная SQLite-база истории сообщений и CSV для экспериментальных рядов. Выбор SQLite соответствует одному серверу и небольшому объёму данных; отдельный сервер СУБД не требуется."),
    p("Ограничения: модель использует только идеальные уровни -1/+1 и инверсию знака; физический радиоканал не симулируется. Защита от битовых ошибок не заменяет сетевое шифрование. Код приглашения не является учётной записью и меняется после перезапуска. Один сервер принимает до 64 открытых TCP-соединений и сообщения от 1 до 8192 байт UTF-8; граница 64/65 проверена локально. История не включена по умолчанию; при включении хранится только на машине сервера и растёт без автоматической очистки. После отключения участника остальные продолжают чат, но доставка пропущенных сообщений не гарантируется. Управление выполняется только через терминал."),
    p("В PDF встроена гарнитура Times New Roman с обычным и полужирным начертаниями. CLI как форма desktop-прототипа и тема требуют согласования с преподавателем; сведений о таком согласовании нет. Пустые строки титула и вклад авторов не следует заполнять вымышленными данными."))
next_page()

# 15. Conclusion and references.
section("Заключение")
add(p("Разработан работающий учебный прототип общего TCP-чата с программной моделью помех, тремя схемами передачи и необязательной SQLite-историей. Опыты подтвердили, что обычное повторение исправляет периодическое одиночное повреждение в каждой тройке, а перемежение помогает против короткой серии, сохраняя ту же избыточность. Выбор схемы зависит от характера помех: перемежение с размером блока восемь неустойчиво к периоду четыре."),
    p("Реализованы исходные CSV, измерение полезной скорости, проверка ошибок ввода и локальная TLS-передача. Следующие этапы - согласование темы и CLI с преподавателем, проверка гипотез о потребностях пользователей, подтверждение входа Tailscale, внешний сетевой тест и окончательное заполнение титульного листа и вклада авторов. Проект остаётся терминальным; C4, UML, BPMN и модель данных фиксируют его архитектуру и процесс доставки сообщения."))
next_page()

section("Список использованных источников")
add(p("1. Требования и темы проектов. Учебный документ «требования и темы.pdf», предоставлен студентами.", SMALL),
    p("2. Баранова И. В. Методические рекомендации по выполнению МДКП. Учебный документ «Требован_МДКП_(Баранова И.В.) (2).pdf».", SMALL),
    p("3. Баранова И. В. Междисциплинарный курсовой проект: идея дисциплины. Учебный документ «МДКП-ИДЕЯ.pdf».", SMALL),
    p("4. СТО 701-2005. Документы текстовые учебные. Требования к оформлению. ЯГТУ. https://ystu.ru/files/other/СТО%20701-2005.pdf", SMALL),
    p("5. СТО 702-2005. Документы текстовые учебные. Требования к оформлению титульных листов. ЯГТУ. https://ystu.ru/files/other/СТО%20702-2005.pdf", SMALL),
    p("6. WeeChat. Официальный сайт проекта. https://weechat.org/", SMALL),
    p("7. Matrix.org. About Matrix. https://matrix.org/about/", SMALL),
    p("8. Tailscale. Funnel: официальная документация. https://tailscale.com/docs/features/tailscale-funnel", SMALL))

next_page()
section("Приложение А. Повторение эксперимента")
add(p("Из папки проекта выполните последовательно: python3 experiment.py; python3 random_experiment.py; python3 throughput_experiment.py. Первые две команды считают модельные ошибки без сети, третья проводит локальные TCP-передачи. Затем сравните CSV в results с таблицами 6–8. Для проверки программы выполните python3 -m unittest discover -s tests -v.", PLAIN),
    p("Проверка истории: запустить сервер с --history-db history.sqlite3, открыть двух клиентов, отправить сообщение, остановить и вновь запустить сервер с тем же файлом. Новый клиент должен получить событие history. Это сценарий работы с реляционным хранилищем; без --history-db данные намеренно не сохраняются."))

next_page()
section("Приложение Б. Матрица соответствия")
add(p("Таблица 9 - Функциональные требования: модель, реализация и результат", TABLE_CAPTION),
    matrix_table([
        ["ID", "Модель", "Реализация", "Проверка", "Результат"],
        ["F01", "UTF-8, 1–8192 байт, уровни −1/+1", "to_bits, validate_message_size, receive", "test_channel.py; test_protocol.py", "8192 байт принято; 8193 отклонено"],
        ["F02", "Три схемы; кодовая скорость 1/3", "encode, decode", "test_channel.py; send «Привет»", "Обе защищённые схемы дают 3×"],
        ["F03", "Период, серия, случайная инверсия", "corrupt; параметры шума", "test_channel.py; 5253 серии и 36 000 случайных опытов", "Локально подтверждено"],
        ["F04", "TCP-кадр: длина + JSON", "send_frame, recv_frame, receive", "test_protocol.py; test_chat.py", "Локально подтверждено"],
        ["F05", "C4 и BPMN: одна комната, рассылка", "ChatRoom, run_chat", "test_chat.py; два клиента и выход одного", "Оба получают текст; второй продолжает чат"],
        ["F06", "Закрытый вход по коду", "verify_invite; server --invite", "test_private_server_requires_invite_code", "Неверный код отклонён"],
        ["F07", "SQLite messages; последние 20", "ChatStore; --history-db", "test_storage.py; перезапуск сервера", "История восстановлена"],
        ["F08", "E и BER до/после, восстановление, k", "run_client, differences", "send «Привет»; test_chat.py", "72/288→0/96 при repeat3"],
        ["F09", "CSV: обе BER, доля полных восстановлений, k", "experiment.py; random_experiment.py; throughput_experiment.py", "Повторный запуск; test_experiments.py", "5253 + 36 000 без сети; 180 TCP"],
        ["F10", "TLS-клиент; Funnel как внешний маршрут", "open_connection; run_funnel", "test_tls.py; test_funnel.py; внешний клиент не испытан", "Локальный TLS подтверждён; интернет не проверен"],
        ["F11", "Диагностика порта и Tailscale", "run_doctor", "test_doctor.py; doctor", "Локально подтверждено"],
    ]),
    Spacer(1, 6 * mm),
    p("Статус «подтверждено» означает результат локального теста, а не приёмку преподавателем. Опыты без сети и передачи TCP являются разными наборами; их численности не суммируются как сетевые проверки.", SMALL))

next_page()
section("Приложение Б. Матрица соответствия (продолжение)")
add(p("Таблица 9 - Нефункциональные требования (продолжение)", TABLE_CAPTION),
    matrix_table([
        ["ID", "Модель", "Реализация", "Проверка", "Результат"],
        ["Q01", "Терминальное приложение Python 3.10+", "pyproject.toml; wheel; CLI", "Установка из чистого архива; --help; server; connect", "Локально подтверждено"],
        ["Q02", "Отказ без рассылки при неверном вводе", "recv_frame; валидация join/chat", "test_protocol.py; test_chat.py", "Локально подтверждено"],
        ["Q03", "64 соединения; очередь 32 события", "Лимит; комната; клиент", "test_chat.py: 64/65, полная очередь, медленный клиент", "Предел и изоляция проверены локально"],
        ["Q04", "TLS с проверкой имени; Funnel→loopback", "open_connection; run_funnel", "test_tls.py; внешний Funnel требует другого устройства", "Локальный TLS подтверждён; внешний путь нет"],
        ["Q05", "Одинаковые параметры и сохранённые ряды", "CSV и фиксированное зерно", "Повтор скриптов; сверка результатов", "Локально воспроизводимо; скорость только loopback"],
        ["Q06", "Понятный терминальный запуск", "Краткая инструкция; README; doctor", "Проход инструкции из чистой папки", "Технически проверено; пользовательской оценки нет"],
    ]),
    Spacer(1, 7 * mm),
    p("Внешнее подключение через Funnel остаётся отдельной проверкой: при последней диагностике локальный Tailscale показывал NeedsLogin. Показатели скорости относятся к loopback и не распространяются на интернет. Оценка удобства терминального интерфейса реальными пользователями не проводилась.", SMALL))

next_page()
section("Приложение В. Сценарии использования")
add(p("Таблица 10 - Условия, действия, результаты и ошибки основных сценариев", TABLE_CAPTION),
    table([
        ["Сценарий", "Входные условия", "Действия", "Ожидаемый результат / ошибка"],
        ["Общий чат", "Сервер запущен, порт доступен", "Два клиента входят с разными именами; один отправляет текст", "Оба видят восстановленный текст. Повтор имени отклоняется; при обрыве появляется сообщение."],
        ["Контрольная передача", "Сервер запущен; выбраны схема и помеха", "Клиент отправляет «Привет» в режимах none и repeat3", "Клиент видит текст, ошибки и избыточность. Неверный параметр отклоняется."],
        ["История чата", "Сервер запущен с --history-db; файл доступен", "Отправить сообщение, перезапустить сервер, войти снова", "Выводятся до 20 последних сообщений. Ошибка открытия БД прекращает запуск."],
        ["Внешний доступ", "Tailscale Running, Funnel включён, известен код", "Запустить сервер с --invite; подключиться по DNS через --tls", "TLS-клиент проверяет имя и код. При NeedsLogin или неверном сертификате соединение не устанавливается."],
    ], [38 * mm, 40 * mm, 43 * mm, 49 * mm]),
    Spacer(1, 9 * mm),
    p("Последний сценарий пока подтверждён только локальной проверкой TLS и кода приглашения. Публичный Funnel требует завершения входа в Tailscale и проверки из другой сети; успешное выполнение в данной записке не заявляется."))


document = SimpleDocTemplate(str(OUTPUT), pagesize=A4, leftMargin=30 * mm,
                             rightMargin=10 * mm, topMargin=20 * mm,
                             bottomMargin=20 * mm, title="Передача цифровых сообщений по каналу с помехами",
                             author="Дунаев Игорь Максимович; Чесноков Никита Александрович")
document.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
print(f"Built {OUTPUT}")
