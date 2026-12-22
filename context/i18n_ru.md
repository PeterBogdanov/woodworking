# Локализация (i18n)

boardcam/i18n.py: t(code, lang=None, **params) → строка из locales/<lang>.json.
Порядок языка интерфейса — сохранённый выбор пользователя, затем en (язык браузера игнорируется); сервер: ?lang= -> Accept-Language -> en (resolve_lang), и UI отправляет свой текущий язык в Accept-Language. Fallback: lang -> en -> ключ сам по себе + предупреждение.
Plural: ICU-категории {"one","few","many","other"} (ru) / {"one","other"} (en); babel (backend) / Intl.PluralRules (frontend).
Числа в шаблоне: {x:.Nf}.

Сообщения: design.model.Message(level, code, text|params, feature). API отдаёт {level, code, params|text, feature} (не готовый текст).

server.py: ошибки {"error": {"code", "params"}}; /api/locales (манифест языков), /locales/<lang>.json (словари).
ui/i18n.js: t(code, params), атрибуты data-i18n, переключатель без reload, localStorage boardcam.lang.choice.
scripts/check_i18n.py: паритет ключей/параметров/plural, неиспользуемые/отсутствующие ключи, захардкоженные строки.

Новый ключ: добавить в оба locales/{en,ru}.json. Новый язык: файл locales/<code>.json (meta.name + strings).
