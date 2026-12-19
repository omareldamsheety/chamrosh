# Chamrosh (شامروش)

agent صغير بيشتغل على جهازك انت، وبمفتاحك انت.

الاسم من الطائر الفارسي الأسطوري اللي بيقف على قمة جبل البرز ويلم البذور اللي
بتقع من شجرة الحياة وينشرها في الأرض. المشروع على نفس الفكرة: حاجة صغيرة،
بتحمل اللي اتعلمته، وبتكبر باللي الناس بتضيفه.

- **صفر مكتبات خارجية.** بايثون 3.10 أو أحدث، ومكتبات بايثون القياسية بس.
- **مفتاحك انت، وفاتورتك انت.** بيشتغل مع OpenAI أو Google Gemini أو أي سيرفر
  محلي بيتكلم OpenAI API. مفيش سيرفر في النص، ومفيش حاجة بتتبعت لمكان تاني غير
  للموديل اللي انت ظابطه.
- **الذاكرة ملفات عادية.** في `~/.chamrosh/memory/`، مكتوبة Markdown. افتح
  الفولدر وشوف كل حاجة بيفتكرها.
- **التوسيع بملف واحد.** حطّ ملف `.py` في `~/.chamrosh/plugins/` ويبقى أداة.

بيشتغل عربي وإنجليزي: بيرد باللغة اللي بتكتب بيها.

## التنصيب

```bash
git clone https://github.com/omareldamsheety/chamrosh.git
cd chamrosh
pip install -e .
```

أو من غير تنصيب:

```bash
python -m chamrosh "سلام"
```

## الإعداد

اختار مزوّد واحد. Chamrosh بيستخدم اللي انت ظابطه.

```bash
# OpenAI أو أي endpoint متوافق مع OpenAI
export OPENAI_API_KEY=sk-...
export OPENAI_BASE_URL=https://api.openai.com/v1   # اختياري
export CHAMROSH_MODEL=gpt-4o-mini                  # اختياري، ده الافتراضي

# Google Gemini
export GEMINI_API_KEY=...
export CHAMROSH_MODEL=gemini-2.5-flash             # اختياري، ده الافتراضي
```

أسماء الموديلات بتتغير. لو الافتراضي اتوقف، ظبّط `CHAMROSH_MODEL` على موديل
مفتاحك شغال عليه. السيرفر المحلي مش محتاج مفتاح:

```bash
export OPENAI_BASE_URL=http://localhost:11434/v1
export CHAMROSH_MODEL=llama3.1
```

| المتغير | معناه |
| --- | --- |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | مزوّد متوافق مع OpenAI |
| `GEMINI_API_KEY` | مزوّد Google Gemini |
| `CHAMROSH_PROVIDER` | `openai` أو `gemini`، لو الاتنين متظبطين |
| `CHAMROSH_MODEL` | اسم الموديل |
| `CHAMROSH_MAX_STEPS` | عدد دورات الموديل في السؤال الواحد (افتراضي 12) |
| `CHAMROSH_ALLOW_SHELL` | `1` بيفعّل أداة `run_shell` |
| `CHAMROSH_HOME` | مكان الذاكرة والـplugins (افتراضي `~/.chamrosh`) |

## الاستخدام

```bash
chamrosh "اقرا pyproject.toml وقوللي المشروع ده محتاج إيه عشان يشتغل"
chamrosh "إيه اللي في فولدر التحميلات؟"
chamrosh chat
```

`chamrosh chat` بيفضل فاتح محادثة واحدة. جواه:

```
/exit     خروج
/reset    ينسى المحادثة (ملفات الذاكرة زي ما هي)
/memory   يطبع اللي فاكره
/tools    يعرض الأدوات المحمّلة
```

`chamrosh tools` بيعرض الأدوات من غير ما يبدأ جلسة. و`-v` بيطبع كل نداء أداة
ونتيجته وانت شغال.

## الأدوات

| الأداة | بتعمل إيه |
| --- | --- |
| `read_file` | تقرا ملف نصي |
| `write_file` | تنشئ أو تكتب فوق ملف نصي |
| `list_dir` | تعرض محتويات فولدر |
| `http_get` | تجيب صفحة من URL كنص |
| `remember` | تحفظ ملاحظة في الذاكرة |
| `run_shell` | تشغّل أمر شل — **مقفولة إلا لو بدأت بـ`--allow-shell`** |

`read_file` و`write_file` بيرفضوا أي مسار برّه الفولدر اللي بدأت فيه Chamrosh
وبرّه فولدر `~/.chamrosh`. و`CHAMROSH_ALLOW_ANY_PATH=1` بيرفع القيد ده.

## الذاكرة

```
~/.chamrosh/memory/
├── MEMORY.md          فهرس: سطر لكل موضوع
└── <topic>.md         الملاحظات نفسها
```

Chamrosh بيقرا الفهرس والملاحظات في أول كل جلسة، وبيكتب فيهم بأداة `remember`.
ملفات Markdown عادية: عدّل أو امسح أي حاجة، والجلسة اللي بعدها هتشوف التغيير.
ومفيش أي حاجة بتترفع لمكان.

## الإضافات (Plugins)

انقل [`examples/plugins/word_count.py`](examples/plugins/word_count.py) إلى
`~/.chamrosh/plugins/`. الإضافة عبارة عن dict ودالة:

```python
TOOL = {
    "name": "word_count",
    "description": "Count the words in a piece of text.",
    "parameters": {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
}

def run(text):
    return f"{len(text.split())} words"
```

الأداة بتتحمّل أول ما تبدأ Chamrosh تاني. ولو إضافة فشلت في التحميل، بتتبلّغ
مرة واحدة وبتتخطى: مش بتوقف البرنامج، ومش بتقدر تحل مكان أداة أساسية.

## الحلقة (إزاي بيشتغل)

```
رسالتك -> الموديل -> نداء أدوات -> نتايج الأدوات -> الموديل -> ... -> الرد
```

الحلقة في `chamrosh/agent.py`. بتقف عند أول رد من غير نداء أدوات، أو بعد
`max_steps` دورة، أو لو نفس نداء الأداة اتكرر تلات مرات. وأي فشل في أداة
بيرجع للموديل كنص (`ERROR: ...`)، يعني مسار غلط بيصححه الـagent بدل ما البرنامج
يقع.

## التطوير

```bash
pip install -e ".[dev]"
pytest
```

الاختبارات بتستخدم موديل وهمي وطبقة HTTP وهمية، فبتشتغل من غير إنترنت ومن غير
مفتاح. بتغطي الحلقة (نداء أداة ناجح، أداة بترجع خطأ، الوصول للحد الأقصى، منع
تكرار النداء)، وكل أداة أساسية، وتحميل الإضافات، وقراءة متغيرات البيئة، وشكل
الطلب والرد في المزوّدين.

## الحالة

النسخة 0.1.0: حلقة واحدة، ست أدوات، ذاكرة، إضافات، مزوّدين، وواجهة سطر أوامر.
صغيرة بالقصد، عشان تفضل مفهومة. اللي لسه مش موجود: streaming، وكلاء فرعيين،
تشغيل مجدول، وواجهة ويب.

## الترخيص

MIT. شوف [LICENSE](LICENSE).

Read this in English: [README.md](README.md)
