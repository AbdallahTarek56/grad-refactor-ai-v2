# سجل التجارب

انسخ `run-template.json` لكل تجربة تدريب، واربطه بـIssue وPR والبيانات والـAdapter. لا ترفع
ملفات تحتوي كود مستخدم خاص أو أسرارًا. تشغيل التدريب الفعلي يكتب أيضًا
`runs/<name>/run-manifest.json` (dataset sha256، resolved model commit، نسخ الحزمة، العتاد،
seed، ذروة الذاكرة، checksum الـAdapter، وsmoke generation بفحص AST فقط).

## مخرجات التقييم الحالية (منفذة فعليًا)

> **تنبيه منهجي مهم (NFR06):** الملفان `evaluation_summary.json` و`dataset_test_summary.json`
> يسجلان نتائج خط الأساس الحتمي **`--baseline mock` (`mock-refactor-v2` على CPU)** وليس نموذج LLM حقيقيًا
> (ويظهر فيهما حقل `base_model: Qwen/Qwen2.5-Coder-1.5B-Instruct` فقط كقيمة التهيئة الافتراضية للمسار وقتها، مع `provider_unavailable` لمجموعتي C وD).
> أما **نتائج الموديل الحقيقي والـAdapter المدرب على GPU** فآخرها في `e1e2_full_*` (تشغيل ما بعد
> E1/E2 في 2026-12-08)، والقياس السابق محفوظ للمراجعة التاريخية في `dataset_test_finetuned_*`.

| الملف | الوصف |
|---|---|
| `e1e2_full_results.csv` | آخر تقييم حقيقي كامل على split الاختبار (48 حالة × 4 مجموعات = 192 صفًا، `0` حالات `provider_unavailable`): A/B بالموديل الأساسي `Qwen/Qwen2.5-Coder-3B-Instruct` (`--baseline base`) وC/D بـ **fp16 LoRA Adapter** (`runs/lora-fp16/adapter`) مع `--candidates 3` واختيار AST فقط. |
| `e1e2_full_summary.json` | تجميع ما بعد E1/E2: A (`refactor_success_rate = 0.6875`, findings `0.5938`, clean `0.8750`), B (`0.6667`, findings `0.5312`, clean `0.9375`), C (`0.9583`, findings `0.9375`, clean `1.0000`), D (`1.0000`, findings `1.0000`, clean `1.0000`, `test_pass_rate = 1.0000`, `overall_acceptance_rate = 0.9167`). |
| `e1e2_full_check.json` | فحص حالات `long-parameter-list` الأربع (A/B `0/4`، C/D `4/4` مع `uncertain`) وقائمة صفوف الفشل. |
| `e1e2_full_stats.json` | جداول Wilson وMcNemar الدقيق والتكلفة المقاسة، مولدة من نفس CSV عبر `scripts/evaluation_stats.py`. |
| `e1e2_full_run_meta.json` | بيانات الـkernel والعتاد والأمر وSHA-256 للـAdapter وملفات النتيجة (NFR05). |
| `dataset_test_finetuned_results.csv` | القياس السابق قبل E1/E2 (نفس التصميم 48 × 4)؛ يبقى للمقارنة التاريخية ولا يُستخدم كقياس حالي. |
| `dataset_test_finetuned_summary.json` | تجميع ما قبل E1/E2: A `0.6042`, B `0.7500`, C `0.4583` (كانت `findings=[]`), D `0.9167` (حالات long-param مرفوضة بحارس التوقيع). |
| `evaluation_results.csv` | سجل حالة لكل تشغيل على المجموعة المدمجة (4 حالات × 4 مجموعات) باستخدام `--baseline mock` (`mock-refactor-v2` لـ A/B و`provider_unavailable` لـ C/D). |
| `evaluation_summary.json` | تجميع المجموعة المدمجة باستخدام `--baseline mock`؛ قيم `null` في C/D تعني «لم يُقس» لغياب Adapter وقت التشغيل. |
| `dataset_test_results.csv` | سجل مرجعي لـ `--baseline mock` (`mock-refactor-v2` على CPU) على split الاختبار (A وB فقط + `provider_unavailable` لـ C/D) مع `original_code` و`refactored_code`. |
| `dataset_test_summary.json` | تجميع مرجعي لخط الأساس الحتمي `mock-refactor-v2` (`0.4583` إجمالي / `0.1875` findings / `1.0` clean-control). |
| `review/packet.md` | عبوة المراجعة البشرية العمياء (مُعادة التوليد لأربع مرشحين A/B/C/D من `e1e2_full_results.csv`). |
| `review/score_sheet.csv` | صفوف تقييم فارغة (correctness / readability / maintainability 1–5) يعبّئها المراجعون يدويًا. |
| `review/review_key.csv` | خريطة المرشح → المجموعة الحقيقية؛ للجهة المنسقة فقط. |
| `review/review_summary.json` | يُنشأ فقط بعد تعبئة تقييمات بشرية عبر `scripts/aggregate_blind_review.py`. |

إعادة التوليد:

```bash
uv run python -m evaluation.harness --groups A B C D --include-code --output-dir experiments
uv run python -m evaluation.harness --dataset data/curated.jsonl --split test \
  --name dataset_test --include-code --output-dir experiments
uv run python -m evaluation.harness --dataset data/curated.jsonl --split test \
  --groups A B C D --adapter-path runs/lora-fp16/adapter \
  --base-model Qwen/Qwen2.5-Coder-3B-Instruct --baseline base --candidates 3 \
  --timeout 900 --include-code --name dataset_test_e1e2 --output-dir experiments
uv run python scripts/evaluation_stats.py --csv experiments/e1e2_full_results.csv \
  --json experiments/e1e2_full_stats.json
uv run python scripts/prepare_blind_review.py \
  --results experiments/e1e2_full_results.csv --output-dir experiments/review --force
```

ملاحظات منهجية:

- منذ E1 تتلقى المجموعات A وB وC نفس AST findings؛ لم يبقَ فرق معلومات لصالح A/B، والفرق بين A وB غير قابل للتمييز إحصائيًا في هذا التشغيل (33 مقابل 32، exact McNemar `p=1.0`). الفرق الكبير يظهر مع الـAdapter: C `46/48` وD `48/48`.
- حالات `long-parameter-list` الأربع: A وB ما زالا `0/4`، بينما C وD اجتازاها `4/4` بعد E2 باستخدام اختبارات الدخان المؤلفة (تغيير التوقيع مسموح لهذا النوع وحده). حكم المراجعة في C/D لهذه الأربع `uncertain` لا `approved`؛ لذلك `refactor_success=48/48` لكن `overall_acceptance_rate=0.9167`.
- في A/B أربعة صفوف حصلت على `approved` بينما القاعدة ما زالت قائمة (`duplicate-code` في A وB، و`deep-nesting` في B)، فـ`refactor_success` أقل من `approved` هناك؛ الفحص البنيوي هو الحكم لا حكم المراجعة.
- ستة صفوف `tests_available=false` (A ثلاثة، B اثنان، C واحد) تبقى في مقام `refactor_success` ولا تدخل في مقام `test_pass_rate`؛ لا تُملأ نتائجها المفقودة بأصفار.
- نجاح clean-control يعني ترك كود نظيف دون تغيير مع الحفاظ على سلوكه، ويُعرض منفصلًا عن نجاح حالات findings.
- `--candidates N` يختار بين المرشحين بتحليل AST فقط، بلا تنفيذ أي مرشح (NFR01).
- التشغيل الفعلي تم بمسار **native fp16 LoRA** (`load_in_4bit=false`, `optim=adamw_torch`) وليس QLoRA 4-bit.
