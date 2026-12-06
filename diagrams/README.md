# Схемы проекта channel-lab

Схемы описывают **текущую терминальную реализацию**. Они построены по `channel_lab.py`, а не по предполагаемому веб-интерфейсу. Публичный путь через Tailscale Funnel показан как предусмотренный кодом сценарий; подключение из другой сети пока не подтверждено испытанием.

## Готовые изображения C4

- [`c4_context.dot`](c4_context.dot) → [`c4_context.svg`](c4_context.svg): кто пользуется системой и какую роль играет внешняя служба Funnel.
- [`c4_container.dot`](c4_container.dot) → [`c4_container.svg`](c4_container.svg): место кодирования, внесения помех, декодирования и сбора статистики в клиенте, сервере и экспериментальных скриптах; также история и внешний TLS-вход.
- [`message_delivery.bpmn`](message_delivery.bpmn) → [`message_delivery.svg`](message_delivery.svg), [`message_delivery.png`](message_delivery.png): BPMN 2.0-процесс от ввода сообщения до постановки текста в очереди участников; две дорожки (клиент и сервер). PNG сохранён для вставки в PDF с трёхкратным масштабом браузерного рендера.

Команда для повторной сборки (из корня проекта):

```bash
dot -Tsvg diagrams/c4_context.dot -o diagrams/c4_context.svg
dot -Tsvg diagrams/c4_container.dot -o diagrams/c4_container.svg
```

Здесь «контейнер» означает исполняемую программу или хранилище в смысле C4, а не Docker-контейнер. Каждый клиент запускает собственный процесс из одного и того же Python-пакета. Кодирование и программная помеха происходят до TCP на стороне отправителя; сервер декодирует поток, но не знает исходных битов и потому не может считать итоговую BER. В режиме `send` клиент после ответа сервера считает BER канала и результата, признак полного восстановления и избыточность. В общем чате отправитель показывает только BER внесённой помехи, потому что сервер рассылает восстановленный текст без исходных битов. Скрипты эксперимента отдельно считают обе BER и долю полностью восстановленных сообщений; эти опыты выполняются без сети, кроме скоростного TCP-скрипта. Стрелки на контейнерной схеме обозначают направление исходного запроса; ответы и рассылка идут по уже открытым соединениям в обратном направлении. База SQLite создаётся только при `server --history-db`; в ней одна таблица `messages`, и новым участникам выдаётся до 20 последних записей.

## UML-диаграммы PlantUML

- [`use_case.puml`](use_case.puml): UML-диаграмма вариантов использования терминальной программы.
- [`sequence.puml`](sequence.puml) → [`sequence.svg`](sequence.svg), [`sequence.png`](sequence.png): сценарий рассылки сообщения двум участникам.
- [`experiment_sequence.puml`](experiment_sequence.puml): одиночная передача `send` с измерением ошибок.
- [`components.puml`](components.puml) → [`components.svg`](components.svg), [`components.png`](components.png): структурная диаграмма компонентов кодирования, передачи и рассылки.
- [`data_model.puml`](data_model.puml): фактическая необязательная таблица истории SQLite.

`sequence.puml` и `components.puml` проверены официальным PlantUML 1.2026.10 (`--check-syntax`) и сохранены в SVG и PNG. Изображения открыты и визуально проверены. Остальные `.puml` остаются исходниками, без утверждения об их визуальной проверке. В сценариях `sequence` статистику ошибок вычисляет клиент: сервер лишь декодирует поток и для `send` возвращает восстановленные биты. В чате сервер вызывает `ChatRoom.broadcast_message`, комната ставит событие в очереди, отдельные потоки записи отправляют его всем подключённым клиентам. Сервер не возвращает статистику ошибок в чате.

Повторная сборка двух UML-рисунков после получения [официального JAR](https://plantuml.com/en/download):

```bash
java -jar plantuml.jar --check-syntax diagrams/sequence.puml diagrams/components.puml
java -jar plantuml.jar --svg diagrams/sequence.puml diagrams/components.puml
java -jar plantuml.jar --png diagrams/sequence.puml diagrams/components.puml
```

`message_delivery.bpmn` проверена по официальной схеме OMG `BPMN20.xsd` вместе с её зависимостями `BPMNDI.xsd`, `Semantic.xsd`, `DI.xsd`, `DC.xsd`: валидатор `lxml.etree.XMLSchema` вернул `True`. Файл импортирован в **bpmn-js Viewer 18.31.0** без предупреждений (`warnings: []`), после чего Viewer создал SVG. Визуальное отображение проверено. Это описательная модель сквозного процесса, а не исполняемый workflow (`isExecutable="false"`). Переход между дорожками показывает передачу TCP-кадра; в BPMN это один абстрактный процесс с двумя ролями. Модель не включает подсчёт ошибок: в реальном коде его выполняет клиент после отправки.

## Основания для нотации

- [C4: контекст системы](https://c4model.com/diagrams/system-context), [C4: контейнеры](https://c4model.com/diagrams/container), [C4: правила подписей и легенды](https://c4model.com/diagrams/notation). C4 не предписывает конкретные цвета и формы, но требует понятных типов элементов, описаний, связей и легенды.
- [Graphviz: язык DOT](https://graphviz.org/doc/info/lang.html) и [командная строка](https://graphviz.org/doc/info/command.html). SVG-файлы собраны локальным `dot` версии 14.1.2.
- [PlantUML: sequence](https://plantuml.com/sequence-diagram), [component](https://plantuml.com/component-diagram), [use case](https://plantuml.com/use-case-diagram), [ER](https://plantuml.com/er-diagram), [командная строка](https://plantuml.com/command-line): синтаксис текстовых UML-исходников и команды проверки/рендера.
- [OMG: BPMN 2.0.2](https://www.omg.org/spec/BPMN/About-BPMN/) и [официальные машинные схемы BPMN](https://www.omg.org/spec/BPMN/machine-readable): нормативная основа проверки созданного XML-файла.
- [bpmn-js Viewer](https://github.com/bpmn-io/bpmn-js): средство импорта BPMN XML и экспорта SVG, использованное для проверки и изображения `message_delivery.svg`.
