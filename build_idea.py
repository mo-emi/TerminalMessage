"""Create a concise filled version of the MДКП-ИДЕЯ project stages."""

import os
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
)


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "МДКП_ИДЕЯ_заполнено.pdf"
FONT_DIR = Path.home() / ".local/share/fonts"
REGULAR_FONT = Path(os.environ.get(
    "CHANNEL_LAB_REPORT_FONT_REGULAR", FONT_DIR / "Times_New_Roman.ttf"))
BOLD_FONT = Path(os.environ.get(
    "CHANNEL_LAB_REPORT_FONT_BOLD", FONT_DIR / "Times_New_Roman_Bold.ttf"))
pdfmetrics.registerFont(TTFont("TNR", str(REGULAR_FONT)))
pdfmetrics.registerFont(TTFont("TNR-Bold", str(BOLD_FONT)))
pdfmetrics.registerFontFamily("TNR", normal="TNR", bold="TNR-Bold")

normal = ParagraphStyle(
    "Normal", fontName="TNR", fontSize=11.5, leading=14.2,
    spaceAfter=5, textColor=colors.HexColor("#202020"),
)
title = ParagraphStyle(
    "Title", parent=normal, fontName="TNR-Bold", fontSize=16,
    leading=19, alignment=TA_CENTER, spaceAfter=8,
)
subtitle = ParagraphStyle(
    "Subtitle", parent=normal, alignment=TA_CENTER,
    fontSize=10.5, leading=13, spaceAfter=8,
)
section = ParagraphStyle(
    "Section", parent=normal, fontName="TNR-Bold", fontSize=12.5,
    leading=16, spaceBefore=11, spaceAfter=6,
)
small = ParagraphStyle(
    "Small", parent=normal, fontSize=10, leading=12.5,
    textColor=colors.HexColor("#4b4b4b"),
)


def item(label, answer):
    return Paragraph(f"• <b>{label}.</b> {answer}", normal)


def block(heading, entries):
    result = [KeepTogether([
        Paragraph(heading, section), item(*entries[0]),
    ])]
    result.extend(item(label, answer) for label, answer in entries[1:])
    return result


story = [
    Paragraph("МДКП — идея проекта: заполненные этапы", title),
    Paragraph("Тема № 21 «Передача цифровых сообщений по каналу с помехами»<br/>"
              "Проект Terminal Message · Дунаев Игорь Максимович, Чесноков Никита Александрович", subtitle),
    HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#8a8a8a")),
    Spacer(1, 6),
]

story += block("Этап 1. Концепция", [
    ("Проблема", "Искажение битов делает сообщение нечитаемым; обычный чат не показывает, как кодирование помогает его восстановить."),
    ("Актуальность", "На работающем сетевом примере можно сравнить передачу без защиты и с защитой при одинаковых помехах."),
    ("Заказчик", "Учебная постановка МДКП; внешний заказчик и инвестор пока не определены."),
    ("Целевая аудитория", "Студенты и преподаватель для опытов; участники общего чата для проверки обмена сообщениями."),
    ("Цель", "Создать терминальный TCP-чат с моделью помех и измерением ошибок при разных схемах кодирования."),
    ("Границы", "Одна общая комната до 64 подключений; текст — от 1 до 8192 байт UTF-8. Помехи моделируются программно."),
])

story += block("Этап 2. Исследование", [
    ("Пользователь", "Предполагаемые роли: участник чата, владелец сервера, студент-исследователь и преподаватель."),
    ("Проблемы", "Участнику нужен понятный вход в чат; исследователю — наблюдаемая порча и восстановление битов."),
    ("Потребности", "Это проектные гипотезы по сценарию. Интервью, опросы и CustDev ещё не проводились."),
    ("Сценарий", "Два клиента подключаются к одному серверу, обмениваются текстом; затем автор сравнивает режимы помех и кодирования."),
])

story += block("Этап 3. Требования и техническое задание", [
    ("Проблема и цель", "Сделать ошибки в цифровом сообщении видимыми и оценить, когда кодирование восстанавливает исходный текст."),
    ("Аудитория и сценарии", "Пользователи общего чата и учебного эксперимента; основной сценарий — подключение, отправка и получение сообщения."),
    ("Функциональные требования", "До 64 клиентов, код приглашения, 3 схемы кодирования и 4 режима помех; статистика ошибок и необязательная история."),
    ("Нефункциональные требования", "Работа из терминала на Python; текст до 8192 байт; TLS для публичного подключения."),
    ("Ограничения", "Помехи вносятся программно до передачи по TCP; внешний доступ через Funnel пока не проверен из другой сети."),
    ("Интерфейс", "Команды терминала для сервера, чата и опыта; при запуске показываются адрес, порт и состояние подключения."),
    ("Критерии готовности", "Проверены 64/65 подключений, предел 8192/8193 байт, неверный код, отключение участника и все режимы кодирования и помех."),
])

story += block("Инженерная часть: модели, архитектура, данные", [
    ("BPMN — процесс", "Ввод текста → кодирование → модель помех → TCP-сервер → декодирование → рассылка участникам."),
    ("UML — поведение", "Акторы: участник и владелец сервера; диаграммы показывают вход, отправку, проверку приглашения и получение сообщения."),
    ("C4 — архитектура", "Клиент кодирует и вносит помехи, сервер декодирует и рассылает текст; клиент и опытные скрипты считают статистику."),
    ("ER — данные", "Для истории используется таблица messages: отправитель, текст, схема кодирования, время и идентификатор записи."),
    ("Выбор базы", "SQLite достаточно для небольшой локальной комнаты и не требует отдельного сервера БД; история включается только по желанию."),
])

story += block("Прототип и проверка", [
    ("Работающий сценарий", "Сервер запускается в терминале; два клиента подключаются, пишут в общий чат и видят сообщения друг друга."),
    ("Эксперимент", "Для «Привет» при перевороте каждого четвёртого бита: без защиты остаётся 24 ошибки из 96, с тройным повторением — 0."),
    ("Тестирование", "32 автоматических теста; 5253 опыта с сериями и 36 000 прогонов со случайными помехами."),
    ("Открытая проверка", "Публичный вход через Tailscale Funnel и запуск на реальном Windows-компьютере ещё нужно испытать с другом."),
])

story += block("Материалы для защиты", [
    ("Комплект", "Концепция, ТЗ, BPMN/UML/C4/ER, архитектура, SQLite-модель, код прототипа, тесты, документация и презентация."),
    ("Завтрашний показ", "Кратко представить проблему и схему, затем показать локальный чат двух клиентов и сравнение двух режимов передачи."),
])

story += [Spacer(1, 5), Paragraph(
    "Статус: терминальный формат ещё не согласован с преподавателем. "
    "Этот лист заполняет этапы документа «МДКП-ИДЕЯ.pdf» и не заменяет весь курсовой проект.",
    small,
)]


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("TNR", 9)
    canvas.setFillColor(colors.HexColor("#606060"))
    canvas.drawString(48, 30, "Terminal Message · МДКП, тема № 21")
    canvas.drawRightString(A4[0] - 48, 30, str(doc.page))
    canvas.restoreState()


SimpleDocTemplate(
    str(OUTPUT), pagesize=A4, rightMargin=48, leftMargin=48,
    topMargin=42, bottomMargin=49, title="МДКП — идея проекта: заполненные этапы",
    author="Дунаев Игорь Максимович; Чесноков Никита Александрович",
).build(story, onFirstPage=footer, onLaterPages=footer)
print(OUTPUT)
