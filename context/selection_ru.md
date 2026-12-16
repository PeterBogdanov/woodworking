# Модуль selection (выбор фрез и выполнимость)

rules.py: plan(design, lib, material, overrides, options, lang) → Plan.
Роли: surface / rough / finish / profile / groove. Для каждой — подбор фрезы из библиотеки по типу и роли,
с «причиной» (reasons) или «отказом» (refusals).

messages.py: стабильные коды отказов → i18n-ключи selection.* (FINISH_FILLET, ROUGH_NONE, WALL_MIN, BLANK_FIT, PROFILE_NONE, GROOVE_TOOL, ...).

Переопределения: job.tools = {роль: id} — принудительно взять фрезу; если её нет / нет роли → отказ.

Торцовка: если blank толще изделия — flatten on/auto (нужна фреза с ролью surface) или off (строгать вручную; профиль режет всю толщину).

Контур: profile_mode auto → full если хватает режущей части, иначе flip (две установки). need = max(thick, blank.thick) + profile_extra.

Проверки: WALL_MIN (стенки), FLOOR_MIN (дно), BLANK_FIT/FIELD (вписывается в заготовку/поле станка),
FINISH/ROUGH_FITS (фреза влезает), PROFILE_LOC (длина контурной фрезы).
