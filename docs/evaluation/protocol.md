# منهج تقييم المنصة والموديل

الحالة: البروتوكول منفذ في `src/evaluation/harness.py` و`src/evaluation/metrics.py`. آخر قياس
كامل A–D جرى على Kaggle Tesla T4 بموديل `Qwen/Qwen2.5-Coder-3B-Instruct` وبـAdapter fp16 LoRA:
192 صفًا وصفر `provider_unavailable` في `experiments/e1e2_full_*` (قسم «إعادة التشغيل الكاملة»
أدناه). القياس السابق قبل إصلاحي E1/E2 محفوظ كما هو في `experiments/dataset_test_finetuned_*`
ولا يُعاد تفسيره كأنه قياس ما بعد الإصلاح. عند غياب الـAdapter أو تعذر تحميله تبقى القاعدة:
`provider_unavailable` مع سبب خام وقيم مجمعة `null` — لا أصفار ولا نسب مزيّفة (NFR06).

## مجموعات المقارنة

| المجموعة | الموديل | تنظيم العمل |
|---|---|---|
| A | الأساسي | دور واحد مع نفس أدوات التحقق المتاحة |
| B | الأساسي | تحليل وتعديل ومراجعة |
| C | مخصص في دور التعديل | دور واحد |
| D | مخصص في دور التعديل مع بقية الأدوار الأساسية | تحليل وتعديل ومراجعة |

**عدالة المقارنة A/B:** المجموعة A تتلقى الآن نفس findings التي ينتجها محلل AST وتمررها إلى
المجموعة B. قبل هذا التعديل كانت A تنادي المزود بقائمة findings فارغة، فكانت نسبة قبولها تقيس
ترك الكود دون تغيير لا جودة إعادة الصياغة. الفرق المتبقي بين A وB هو التنظيم (دور واحد مقابل
ثلاثة أدوار مع مراجعة وإعادة محاولة محدودة) لا غياب المعلومات.

**مزود الأساس:** `--baseline mock` (الافتراضي) يستخدم المزود الحتمي على CPU لمقارنة تنظيمية
قابلة لإعادة الإنتاج؛ `--baseline base` يستخدم الموديل الأساسي الحقيقي نفسه الذي يُبنى عليه
الـAdapter، وهو اللازم قبل أي ادعاء بأن التدريب أضاف قيمة. يُمرَّر اسم الموديل عبر
`--base-model` أو يُقرأ من `adapter_config.json` عند وجود Adapter.

المجموعة C وD تُنادي `LocalModelProvider(model_name="fine-tuned-lora-adapter",
adapter_path="runs/lora-first/adapter")` حسب مخرج التدريب في `configs/training.example.json`.
إن غاب `adapter_config.json` أو تعذّر تحميل الموديل، تُسجَّل الحالة `provider_unavailable` ولا
يُستبدل الـAdapter صامتًا بموديل أساسي. نثبت البيانات ونسخة الأدوات وأنواع المهام وسياسة
التوليد، ونقارن تحت سقف إجمالي للاستدعاءات والتوكنز موزع على الأدوار، ولا ننسب فرق الموارد كله
إلى المعمارية.

## المقاييس المنفذة

- `syntax_validity_rate`: نسبة النتائج القابلة للتحليل كـPython من الحالات المنفذة.
- `test_pass_rate`: نسبة اجتياز الاختبارات المتاحة (اختبار المستخدم أو الذهبية المولدة) مع
  إظهار عدد الحالات المغطاة. تكون `null` عند عدم وجود أي حالة قابلة للاختبار، لا `1.0` مزيّفة.
- `smell_rule_resolved` لكل حالة: هل اختفت القاعدة المعلنة (`expected_rule`) من المرشح وفق
  تحليل AST؟ تكون `null` لسجلات clean-control لأنها لا تحمل قاعدة مستهدفة.
- `smell_resolution_rate`: نسبة الحالات التي حُلّت فيها القاعدة المعلنة من بين حالات findings
  المنفذة فقط. لا تُحسب clean-control في مقامها.
- `refactor_success` لكل حالة: `syntax_valid` **و** `preserved_symbols` **و**
  `tests_available` **و** `tests_passed` **و** `smell_rule_resolved is not False`.
  أي أن النجاح يتطلب كودًا صالحًا، وحفظ الرموز العلوية، واختبارات متاحة وناجحة، وعدم ترك
  القاعدة المعلنة قائمة.
- `refactor_success_rate`: نسبة `refactor_success` من الحالات المنفذة.
- `findings_refactor_success_rate`: نفس النسبة على حالات findings وحدها.
- `clean_control_success_rate`: نفس النسبة على clean-control وحدها. النجاح هناك يعني ترك الكود
  النظيف كما هو مع الحفاظ على سلوكه، وليس إصلاح عيب غير موجود. الفصل ضروري لأن clean-control
  لا يجوز أن تتضخم به نسبة نجاح الإصلاح.
- `overall_acceptance_rate`: نسبة الحالات المقبولة (حكم مراجعة `approved` على الأقل).
- `execution_pass_at_1`: نجاح المحاولة الأولى قبل أي إعادة — نسبة مرجحة بالحالات القابلة للاختبار.
- `codebleu_score_mean`: صيغة CodeBLEU بأوزان متساوية (0.25): n-gram BLEU بتنعيم add-1،
  n-gram مرجح بالكلمات المفتاحية (وزن 5.0)، تطابق AST بنيوي، وتشابه Data-Flow Dice —
  نسخة Python موثقة في `src/evaluation/metrics.py`.
- `ast_similarity_mean`: نسبة LCS على عقد AST المعلّقة (preorder) — نسخة Python موثقة.
- `mi_improvement_mean`: فرق Maintainability Index (بعد − قبل) من لقطات دور المراجعة.
- `complexity_reduction_pct_mean`: نسبة خفض التعقيد الأقصى للمهمة، وقد تكون سالبة عند إضافة
  بنية جديدة (مثل استخراج دالة)؛ الانخفاض وحده ليس نجاحًا كافيًا.
- الزمن والاستدعاءات والتوكنز وعدد إعادات المحاولة: من `metrics` كل تشغيل.

المقام يشمل المحاولات الفاشلة والمنتهية بالوقت ولا يحذفها. عند صفر حالات منفذة تكون القيم
المجمعة `null` مع حقول `executed_cases` و`provider_unavailable_cases` لبيان السبب.

## Best-of-N والاختيار بلا تنفيذ

`--candidates N` يطلب من المزود المحلي N مرشحين لكل حالة. الاختيار بينهم في
`src/core/candidate_selection.py` يعتمد على تحليل AST فقط: صلاحية syntax، حفظ الرموز العلوية،
اختفاء القواعد المعلنة، وانخفاض عدد findings — **لا يُنفَّذ أي مرشح أثناء الاختيار** (NFR01).
الاختبارات المعزولة تعمل بعد الاختيار فقط وعلى المرشح الفائز، وتُسجل `candidates_generated`
و`selected_candidate` في CSV. عند تعذر توليد أكثر من مرشح (مزود حتمي) تبقى القيمة 1.

## استثناء التوقيع الوحيد: `long-parameter-list`

هدف `long-parameter-list` المقصود هو استبدال قائمة معاملات طويلة بكائن طلب واحد
(`@dataclass`)، أي أن تغيير التوقيع هو الإصلاح نفسه. لذلك، ولهذا النوع وحده:

- يمرَّر `allow_signature_changes=True` من تسمية السجل في `data/curated.jsonl`، لا من ناتج
  النموذج (NFR06)؛
- لا يعاقب `score_candidate` تغيير التوقيع بالدرجة غير الصالحة، لكنه يظل يسجل
  `signature_violations` في الأدلة؛
- لا يرفض `ReviewAgent` التوقيع مبكرًا، لكنه يشغّل اختبار الدخان المؤلف من
  `data/long_parameter_smoke_tests.json` ويفشل مغلقًا إن غاب؛
- كل الأنواع الأخرى تحتفظ بالحارس الأصلي.

الملف مولَّد حتميًا من نفس قوالب `scripts/generate_curated_dataset.py`، و
`python scripts/export_long_parameter_smoke_tests.py --check` يفشل عند أي انحراف عن
`data/curated.jsonl`. أرقام هذا النوع بعد إعادة التشغيل الفعلية مسجلة في قسم «إعادة التشغيل
الكاملة» أدناه.

## فحص E1/E2 المستهدف (2026-12-07)

شُغّل الـkernel `abdallahtarek123/grad-refactor-ai-e1-e2-check` على 8 حالات مختارة من اختبار
الـ48 (ليست عينة عشوائية): أربع حالات findings لـ`long-parameter-list`، وحالتا clean control
له، وحالة `long-function` وحالة `deep-nesting`. النتيجة 32 صفًا، صفر `provider_unavailable`:

| Group | Success | Findings | Clean | Long-param findings |
|---|---|---|---|---|
| A | 4/8 | 2/6 | 2/2 | 0/4 |
| B | 3/8 | 1/6 | 2/2 | 0/4 |
| C | 7/8 | 5/6 | 2/2 | 3/4 |
| D | 8/8 | 6/6 | 2/2 | 4/4 |

- E2 يعمل: D اجتاز الأربع حالات بالكامل، وC ثلاثًا منها، بينما A وB صفر. الحالات المقبولة في
  C/D سُجلت `review_verdict=uncertain` مع `tests_passed=true`، وهذا متسق مع تعريف
  `refactor_success` لا مع معنى «approved».
- E1 ظاهر في هذه العينة: C وصل إلى 5/6 findings بعد تمرير نفس `analysis.findings` التي يراها A.
- **تحذير التقلب:** الحالة `long-parameter-list-test-01` نجحت عند C في تشغيل الـpilot وفشلت في
  التشغيل المستهدف (اختير مرشح رقم 2 وفشل في smoke test). التوليد يستخدم
  `candidate_temperature=0.7` بدون seed ثابت، لذا نتيجة حالة واحدة بين تشغيلين ليست مستقرة.
- D استخدم retry واحدًا في `long-function-test-01`: `execution_pass_at_1=0.875` على هذه
  العينة بينما `refactor_success=8/8` بعد الـretry. لا يُقرأ هذا كـpass@1.
- هذه أرقام فحص موجّه فقط، وليست بديلًا عن الـ48. التشغيل الكامل انتهى في 2026-12-08 والقسم
  التالي يسجل نتيجته المقاسة.

الأدلة: `experiments/e1e2_check.json`، `experiments/e1e2_targeted_results.csv`،
`experiments/e1e2_targeted_summary.json`، وملفات الـpilot المجاورة.

## إعادة التشغيل الكاملة بعد E1/E2 (2026-12-08)

شُغّل الـkernel `abdallahtarek123/grad-refactor-ai-e1-e2-full` (slug من `...-eval-e1e2-full`)
على Tesla T4 بالأمر:

```bash
python -m evaluation.harness --dataset data/curated.jsonl --split test --groups A B C D \
  --adapter-path runs/lora-fp16/adapter --base-model Qwen/Qwen2.5-Coder-3B-Instruct \
  --baseline base --candidates 3 --timeout 900 --include-code \
  --output-dir experiments --name dataset_test_e1e2
```

النتيجة 192 صفًا (48 × 4)، صفر `provider_unavailable`، وAdapter SHA-256
`42ae18e5eb26976143077051824e97719222103d4352ca70a24ef1089bb8405f` مطابق للمانيفست. زمن
الـharness داخل الـkernel `~8948` ثانية. الأدلة: `experiments/e1e2_full_results.csv`،
`experiments/e1e2_full_summary.json`، `experiments/e1e2_full_check.json`،
`experiments/e1e2_full_stats.json`، والبيانات الوصفية في `experiments/e1e2_full_run_meta.json`.

| Group | Tests passed | Refactor success | Findings success | Clean success | Approved | pass@1 |
|---|---|---|---|---|---|---|
| A | 34/45 = 0.7556 | 33/48 = 0.6875 | 19/32 = 0.5938 | 14/16 = 0.8750 | 34/48 = 0.7083 | 34/45 |
| B | 35/46 = 0.7609 | 32/48 = 0.6667 | 17/32 = 0.5312 | 15/16 = 0.9375 | 35/48 = 0.7292 | 35/46 |
| C | 46/47 = 0.9787 | 46/48 = 0.9583 | 30/32 = 0.9375 | 16/16 = 1.0000 | 42/48 = 0.8750 | 46/47 |
| D | 48/48 = 1.0000 | 48/48 = 1.0000 | 32/32 = 1.0000 | 16/16 = 1.0000 | 44/48 = 0.9167 | 48/48 |

- `Tests passed` مقامه الحالات التي توفرت لها اختبارات فعلية فقط: 45/46/47/48. ستة صفوف
  `tests_available=false` وفشلها محسوب في `refactor_success` لا في `test_pass_rate`:
  A (`high-complexity-test-02`، `async-function-clean-test-01`، `duplicate-code-test-04`)،
  B (`high-complexity-test-04`، `async-function-test-04`)، C (`async-function-test-04`).
- `Refactor success` على كل الـ48 ويتطلب syntax وsymbols واختبارات ناجحة واختفاء القاعدة.
  لذلك لا يساوي `Approved`: أربعة صفوف حصلت على `approved` بينما القاعدة ما زالت قائمة، وهي
  A `duplicate-code-test-02` وB `deep-nesting-test-02` و`duplicate-code-test-03/04`. هذه
  إيجابيات كاذبة من وكيل المراجعة، والفحص البنيوي هو الحكم في `refactor_success`.
- حالات `long-parameter-list` الأربع: A 0/4، B 0/4، C 4/4، D 4/4. الأربع في C/D تحمل
  `review_verdict=uncertain` مع `tests_passed=true` لأن التوقيع تغيّر؛ اختبارات الدخان المؤلفة
  تتحقق من مواضع النداء، لكن المراجع لا يستطيع تأكيد المستدعين خارج الملف.
- **مقارنة بما قبل E1/E2:** A 29→33، B 36→32 مع بقاء كودهما على حاله تقريبًا؛ هذا الفرق
  (±4 حالات) هو ضجيج التوليد غير المبذور (`candidate_temperature=0.7` بلا seed) وليس أثر إصلاح.
  C انتقل 22→46 بفعل E1 (أصبح يرى findings)، وD انتقل 44→48 بفعل E2 (حالات long-param
  الأربع). هذا تشغيل واحد؛ لا يُقرأ الفرق داخل نطاق الضجيج كدليل، ويُذكر أن الافتراض المسبق
  للإصلاحين موثق في `docs/agent-execution/pending-edits.md` قبل التشغيل.

## الإحصاء المقترن (قياس ما بعد E1/E2)

`python scripts/evaluation_stats.py` يقرأ الافتراضي الآن `experiments/e1e2_full_results.csv`،
ولا يقدّر أي رقم لم ينتجه التشغيل. الجدول مُولَّد من نفس ملف التشغيل الكامل:

| Group | Successes | Cases | Rate | Wilson 95% |
|---|---|---|---|---|
| A | 33 | 48 | 0.6875 | [0.5467, 0.8005] |
| B | 32 | 48 | 0.6667 | [0.5254, 0.7832] |
| C | 46 | 48 | 0.9583 | [0.8602, 0.9885] |
| D | 48 | 48 | 1.0000 | [0.9259, 1.0000] |

| Pair | Both pass | First only | Second only | Both fail | Discordant | exact McNemar p |
|---|---|---|---|---|---|---|
| D vs B | 32 | 16 | 0 | 0 | 16 | 3.1e-05 |
| D vs A | 33 | 15 | 0 | 0 | 15 | 6.1e-05 |
| C vs A | 33 | 13 | 0 | 2 | 13 | 0.000244 |
| A vs B | 29 | 4 | 3 | 12 | 7 | 1.0000 |

- فترات Wilson وصفية لمجموعة الـ48 حالة المؤلفة، وليست استدلالًا على عشيرة عشوائية.
- اختبار McNemar الدقيق ثنائي الطرف على الأزواج المتنافرة هو الادعاء الأساسي: `D vs B` له
  16 زوجًا متنافرًا كلها لصالح D (`p = 3.1e-05`)، و`D vs A` 15 كلها لصالح D (`p = 6.1e-05`).
- `A vs B` (`p = 1.0000`: 4 لصالح A و3 لصالح B) لا يُظهر فرقًا يمكن تمييزه بين الدور الواحد
  وتعدد الأدوار على الموديل الأساسي. الفرق الكبير يظهر مع الـAdapter (C/D).
- الفرق بين تشغيل ما قبل E1/E2 وهذا التشغيل في A وB (±4 حالات) يحدد ضجيج التوليد غير المبذور.
  أي فرق أصغر من هذا النطاق لا يُفسَّر كأثر إصلاح.
- لا تُقارن `1.0000` بنتيجة `0.79` القديمة: المهمة والنموذج الأساسي (3B مقابل 0.5B) وعدد
  الأدوار وعدد المرشحين (3 مقابل 1) وحجم الاختبار (48 مقابل 88) مختلفة.
- جدول ما قبل E1/E2 محفوظ في `experiments/dataset_test_finetuned_*` للمراجعة التاريخية فقط،
  وليس القياس الحالي.

### التكلفة المقاسة

نفس السكربت يطبع تكلفة كل مجموعة من نفس الصفوف: فرق التعقيد السيكلومي وفرق مؤشر القابلية
للصيانة (MI) لكل مرشح قابل للتحليل، مع زمن التوليد والرموز. القيم التالية من التشغيل الكامل:

| Group | n | Complexity Δ mean | median | up / down / same | MI Δ mean | MI up / down / same | Duration ms | Tokens |
|---|---|---|---|---|---|---|---|---|
| A | 45 | -0.24 | 0 | 16 / 7 / 22 | +5.34 | 20 / 18 / 7 | 15948 | 540 |
| B | 46 | -0.37 | 0 | 16 / 9 / 21 | +5.40 | 23 / 18 / 5 | 20716 | 557 |
| C | 47 | -0.57 | 0 | 11 / 9 / 27 | -0.40 | 12 / 19 / 16 | 65734 | 663 |
| D | 48 | -0.50 | 0 | 12 / 8 / 28 | -0.78 | 10 / 22 / 16 | 66656 | 670 |

- `n` هو عدد الصفوف التي تحمل قياس AST؛ الصفوف بلا مرشح قابل للتحليل تبقى فارغة ولا تُملأ
  أصفارًا.
- المتوسط وحده مضلل: وسيط فرق التعقيد صفر في كل المجموعات. في D زاد التعقيد في 12 حالة،
  وانخفض في 8، وبقي كما هو في 28؛ المتوسط السالب (-0.50) تقوده حالات قليلة كبيرة الانخفاض
  (حتى -11). لذلك لا ندّعي انخفاضًا عامًا ولا زيادة عامة في التعقيد، ونفس التحفظ ينطبق على
  متوسط النسبة المئوية السالب (-22.84% في D) لأنه يتضخم بالملفات الصغيرة.
- MI في D تحسّن في 10 حالات وتراجع في 22 وبقي في 16 (وسيط 0، متوسط -0.78): مكسب الدقة لا
  يقابله تحسّن في قابلية الصيانة، ويُذكر ذلك صراحة في التقرير.
- التكلفة: D يستهلك نحو 4.2× زمن A و1.24× رموزه؛ C قريب من D في الزمن. لا تُقرأ الدقة وحدها
  دون هذه التكلفة.

### تمييز بصمة البيانات

`data/manifest.json` (نسخة التدريب على Kaggle) يسجل `c6c810...` لأن الملف هناك بنهايات سطور
CRLF، بينما الملف في المستودع بنهايات LF وبصمته `e5b782...`. المحتوى متطابق؛ لا يُعدَّل المانيفست
يدويًا ولا تُخلط البصمتان في جدول واحد.

## تحميل المزود وتوقيت التوليد

على عتاد CUDA الحقيقي يُحمَّل الموديل مرة واحدة لكل مزود (أساسي ومخصص) ويُعاد استخدامه في كل
الحالات؛ إعادة التحميل لكل حالة كانت ستضاعف زمن التشغيل وتستهلك ذاكرة GPU بلا داعٍ. سقف توقيت
التوليد يُضبط عبر `--timeout` (بالثواني، الافتراضي 900) ويغطي كل مرشحي best-of-N في الاستدعاء
الواحد. انتهاء المهلة لا يُحوَّل إلى `provider_unavailable` ولا يُحذف من المقام: يُسجل صف بحالة
`executed` ونوع فشل `generation_timeout` و`refactor_success=false` حتى تبقى النسبة محسوبة على
كل ما جرى فعليًا (NFR06).

## التصدير وسجل الحالة

كل تشغيل ينتج `experiments/<name>_results.csv` (سجل حالة لكل سطر: knowledge case وgroup
وrefactoring_type وvariant والقاعدة المتوقعة والحالة ونوع الفشل وحكم المراجعة و
`syntax_valid` و`preserved_symbols` و`smell_rule_resolved` و`refactor_success` و`tests_*`
ونِسب المقاييس و`candidates_generated`/`selected_candidate`) و
`experiments/<name>_summary.json` (تجميع لكل مجموعة مع فصل findings/clean). أوامر إعادة الإنتاج:

```bash
# المجموعة المدمجة
uv run python -m evaluation.harness --groups A B C D --output-dir experiments

# split الاختبار من البيانات (48 سجلًا: 32 findings + 16 clean-control)
uv run python -m evaluation.harness --dataset data/curated.jsonl --split test \
  --name dataset_test --include-code --output-dir experiments

# مقارنة A–D مع الموديل الأساسي الحقيقي وBest-of-N عند توفر Adapter
uv run python -m evaluation.harness --baseline base \
  --base-model Qwen/Qwen2.5-Coder-3B-Instruct --candidates 3 \
  --adapter-path runs/lora-fp16/adapter --groups A B C D --output-dir experiments
```

`--load-in-4bit` يفعّل تحميل الموديل بـNF4 عبر bitsandbytes عند توفر CUDA. نتائج test تحفظ دون
تعديل انتقائي، ونذكر إصدار الكود والبيانات في manifest البيانات (`data/manifest.json` يحمل
sha256 للسجلات وطريقة تحقق كل سجل وعدّادات findings/clean).

## المراجعة البشرية

اثنان يراجعان عينة دون معرفة المجموعة إن أمكن، باستخدام rubric واحد، ويسجلان الخلاف وتسويته.
التكافؤ الآلي (اختبارات + CodeBLEU + تشابه AST) مؤشر مرجعي وليس حكمًا دلاليًا كاملًا، ومخرجات
نفس الموديل ليست حكمًا مرجعيًا تلقائيًا.

الأداة المنفذة لهذا البروتوكول: صدّر نتائج split الاختبار مع الكود `--include-code`، ثم:

```bash
uv run python -m evaluation.harness --dataset data/curated.jsonl --split test \
  --name dataset_test_e1e2 --include-code --output-dir experiments
uv run python scripts/prepare_blind_review.py --results experiments/e1e2_full_results.csv \
  --output-dir experiments/review --raters-per-candidate 2 --force
# المراجعون يعبّئون score_sheet.csv يدويًا: correctness / readability / maintainability (1–5)
uv run python scripts/aggregate_blind_review.py --review-dir experiments/review
```

`experiments/review/packet.md` يعرض الأصل والمرشحين بترتيب مبهم لكل حالة؛ الترتيب يُشتق من بذرة
ثابتة فيُعاد إنتاج نفس العبوة بالضبط، و`review_key.csv` للجهة المنسقة فقط. المجمّع لا يختلق شيئًا:
بلا تقييمات بشرية يفشل برسالة صريحة (NFR06)، والصفوف الفارغة أو خارج المقياس تُحصى وتُتخطى، ويطبع
متوسطات كل مجموعة ومدى الخلاف بين المراجعين (mean max-min range، ويحتاج تقييمين على الأقل لكل
عنصر). العبوة الحالية 48 حالة × 4 مرشحين (A/B/C/D) من تشغيل ما بعد E1/E2، و`score_sheet.csv`
فارغ تمامًا (0/384 تقييمًا)؛ لا يُدّعى ثبات إحصائي من عينة بهذا الحجم، والمنهج يُناقش مع الدكتورة
قبل أي استنتاج.

## شروط اعتماد النسخة

المتطلبات P0 P1 المتفق عليها تعمل على جهاز العرض؛ سجل نتائج قابل للإعادة بالملفات أعلاه؛ تحليل
للأخطاء؛ شرح القيود (تشغيل واحد غير مبذور لكل مجموعة، عينة مؤلفة من 48 حالة، أربع حالات
`long-parameter-list` بحكم `uncertain`، والمراجعة البشرية 0/384)؛ وموافقة الدكتورة على تفسير
النتيجة قبل أي ادعاء تفوق. لا نختلق دلالة إحصائية من عينة صغيرة، والأهداف العددية النهائية
تُثبَّت قبل فتح الاختبار النهائي.

## ضوابط التنفيذ على عتاد T4 وعزل الاختبارات

بطاقة T4 بذاكرة 15 GB لا تتسع لتحميل موديل 3B fp16 أساسي وموديل 3B ثانٍ مع Adapter في الوقت نفسه. لذلك ينفّذ `harness.py` مجموعتي A/B أولًا ثم يحرر النموذج الأساسي صراحةً عبر `_release_baseline_provider` (`gc.collect()` و`torch.cuda.empty_cache()`) قبل تحميل الـAdapter لمجموعتي C/D. كما يضع `LocalModelProvider` نماذج fp16 على GPU مباشرةً عبر `device_map="auto"` مع `torch.float16` بدل التحميل على CPU أو الاعتماد على نقل `pipeline(device=...)`، حتى لا تتضاعف الذاكرة أو ينزلق التوليد إلى CPU.

داخل `src/runner/sandbox.py` تُعطَّل إضافات `pytest` الخارجية عبر `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` لإزالة تأخير الإقلاع ومنع تسرب إضافات البيئة المضيفة إلى بيئة الاختبار المعزولة (NFR02)، مع بقاء إضافات `pytest` الأساسية وبوابة حظر الشبكة (`conftest.py`) فعّالة.

## التجربة الاستكشافية وتقسيم الجلسات عند الحاجة

يدعم `evaluation.harness` معامل `--limit N` لتشغيل أول N حالات فقط من split الاختبار. في بيئة Kaggle نبدأ بتجربة استكشافية (`--limit 2`) قبل دفع الحالات الـ48 الكاملة: نتحقق من أن المجموعات الأربع A/B/C/D تعمل جميعها بحالة `executed` (لا `provider_unavailable`) مع مطابقة SHA-256 للـAdapter، ونقيس الزمن المتوقع للتشغيل الكامل. إذا تجاوز الزمن المتوقع حد الجلسة الآمن (~8 ساعات على GPU)، نقسّم المجموعات على جلسات منفصلة (`A B` ثم `C D`) ثم ندمج المخرجات بدون المساس بالمقاييس المقاسة.

