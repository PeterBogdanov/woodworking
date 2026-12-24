# Мастерская: что есть в наличии

Железо, под которое boardcam пишет программы. Обновляйте файл, когда что-то куплено, продано или измерено.
Значения для расчётов лежат в `data/machine.json`, `data/tools.json` и `data/clamps.json`.

## Станок

| что | модель | примечания |
|---|---|---|
| ЧПУ | Onefinity Elite 2 Woodworker | поле 812 × 812 мм |
| Контроллер | Redline RTS-2 + HMI-600 | G-code: [поддерживаемые команды](https://docs.realtimecnc.com/gcodes/) |
| Коробка I/O | Redline Mini I/O (DB25), блок питания 12 В 500 мА | порт ATC, выходы 1 и 2 (5 В, 100 мА). Проверено на станке 2026-12-22: с блоком питания выходы переключаются, без него на выходе 1 напряжения нет. `M64 P0` включает выход с подписью 1 (Output 0 контроллера), то есть подписи на этой коробке верные; на первой партии они были перепутаны |
| Роутер | Bauer 23121E-B | до подключения реле включается своим тумблером; шкала диска из инструкции, тахометром не проверена |

Makita RT0701C сломана; в `data/machine.json` она остаётся вторым профилем роутера.

## Датчики

| что | что находит | где стоит |
|---|---|---|
| [Onefinity 3-Axis XYZ Touch Probe](https://www.onefinitycnc.com/product-page/onefinity-3-axis-xyz-touch-probe) | ноль заготовки: X, Y и Z, передний левый угол | кладётся на заготовку |
| [Onefinity Eazy-Z Tool Setter](https://www.onefinitycnc.com/product-page/eazy-z-tool-setter-elite-series-only) | длину фрезы после смены | закреплён на столе |

Порядок: Home All → замер фрезы на Tool Setter → ноль X Y Z → старт
([гайд Onefinity](https://forum.onefinitycnc.com/t/using-the-toolsetter-with-redline-controller-quickstart-guide/37933)).

## Заказано, ещё не приехало

- IoT Power Relay (Amazon B00WV7GMA2): контроллер сможет включать роутер командами `M3` / `M5`.
  Подключается прямо к выходу Mini I/O, + к + и - к -, отдельный блок питания не нужен ([схема](https://forum.onefinitycnc.com/t/redline-cnc-mini-i-o-wiring-guide-iot-relay-faq/38000), нагрузка до 10 А при 120 В).
  Реле роутера подключается к выходу 1 коробки (Output 0 контроллера): его переключают `M3` / `M5` при шпинделе в режиме On/Off.

## Фрезы

В `data/tools.json` 11 фрез, T1–T11. Какие из них действительно лежат в ящике, пока не подтверждено.

## Прижимы

Два пресета в `data/clamps.json`. Размеры площадок и высота 25 мм не измерены.

## В планах

- Лазерный модуль: [Onefinity J Tech 34W 2-in-1](https://www.onefinitycnc.com/product-page/onefinity-j-tech-34w-laser-2-in-1-laser), выбран 2026-12-24, ещё не куплен ([laser_ru.md](laser_ru.md)).
