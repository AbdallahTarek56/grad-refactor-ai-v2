# External training data

## tssb_bugs.jsonl

Source: Hugging Face dataset `zirui3/TSSB-3M-ext` (https://huggingface.co/datasets/zirui3/TSSB-3M-ext),
license CC-BY-4.0. It extends TSSB-3M:

> Cedric Richter and Heike Wehrheim. 2022. TSSB-3M: Mining single statement bugs at massive
> scale. In Proceedings of the 19th International Conference on Mining Software Repositories
> (MSR '22), 418-422. https://doi.org/10.1145/3524842.3528505

The function source in each record is taken from the original GitHub repository at the
parent commit of the fix (`project_url`, `parent_sha`, `file_path`), under that project's
own license. Built by `training/review_data/fetch_tssb.py`.

### Filter rules

1. Parquet shards used: 0 (of 14).
2. `likely_bug == True`, `in_function == True`, `comodified == False`.
3. The diff removes exactly one line and adds exactly one line, and the two differ beyond
   whitespace.
4. `sstub_pattern` is one of: CHANGE_BINARY_OPERATOR, CHANGE_BINARY_OPERAND, CHANGE_UNARY_OPERATOR, CHANGE_OPERAND, CHANGE_IDENTIFIER_USED, CHANGE_NUMERIC_LITERAL, CHANGE_BOOLEAN_LITERAL, CHANGE_ATTRIBUTE_USED, SWAP_ARGUMENTS, SWAP_BOOLEAN_LITERAL, MORE_SPECIFIC_IF, LESS_SPECIFIC_IF, ADD_FUNCTION_AROUND_EXPRESSION, ADD_METHOD_CALL, CHANGE_CALLER_IN_FUNCTION_CALL, ADD_ELEMENTS_TO_ITERABLE, CHANGE_KEYWORD_ARGUMENT_USED, SAME_FUNCTION_MORE_ARGS, SAME_FUNCTION_LESS_ARGS, SAME_FUNCTION_WRONG_CALLER, SAME_FUNCTION_SWAP_ARGS, CHANGE_CONSTANT_TYPE.
   (CHANGE_OPERAND, SWAP_ARGUMENTS, SWAP_BOOLEAN_LITERAL and CHANGE_CALLER_IN_FUNCTION_CALL
   do not occur in this dataset.)
5. `.py` files only; the path must not match `test|migration|(^|/)docs?(/|$)|(^|/)documentation/|(^|/)conf\.py$|vendor|third[_-]?party|site-packages|(^|/)extern(al)?/|(^|/)lib/python|(^|/)node_modules/` (case-insensitive), so
   tests, migrations, docs, conf.py and vendored code are skipped; `setup.py` is skipped.
6. The commit message first line must not match `\b(style|styling|typos?|format|formatting|formatted|reformat\w*|lint\w*|pep ?8|flake8|pylint|pycodestyle|black|isort|whitespace|cosmetic\w*|version|bump\w*|merge[ds]?|wip)\b` (case-insensitive).
7. Sampling: 6000 candidates, at most 3 per project name (forks of
   one project share the budget), weighted by 1/sqrt(pattern frequency), seed 13.
8. The pre-fix file is fetched from raw.githubusercontent.com at `parent_sha`; files that
   are gone (404) are skipped. The file must parse with Python 3.11 `ast`.
9. The removed line is located at the hunk header line number (or the nearest line within
   60 lines with the same stripped text). The innermost enclosing function or method,
   decorators included, must be 4 to 80 lines long. The fixed function
   (removed line replaced by the added line, original indentation kept) must parse.

### Counts

| Stage | Count |
|---|---|
| Rows after filters 2-6 | 59970 |
| Candidates sampled | 6000 |
| Distinct files to fetch | 5997 |
| Files available (fetched or cached) | 5554 |
| Files missing (404) | 443 |
| Fetch errors | 0 |
| Records kept | 3165 |

Kept records by `sstub_pattern`:

| sstub_pattern | Records |
|---|---|
| CHANGE_IDENTIFIER_USED | 329 |
| CHANGE_BINARY_OPERAND | 298 |
| ADD_FUNCTION_AROUND_EXPRESSION | 297 |
| SAME_FUNCTION_MORE_ARGS | 297 |
| CHANGE_ATTRIBUTE_USED | 274 |
| ADD_METHOD_CALL | 237 |
| CHANGE_NUMERIC_LITERAL | 224 |
| MORE_SPECIFIC_IF | 193 |
| SAME_FUNCTION_LESS_ARGS | 167 |
| CHANGE_KEYWORD_ARGUMENT_USED | 127 |
| ADD_ELEMENTS_TO_ITERABLE | 121 |
| CHANGE_BINARY_OPERATOR | 120 |
| CHANGE_BOOLEAN_LITERAL | 107 |
| LESS_SPECIFIC_IF | 102 |
| SAME_FUNCTION_WRONG_CALLER | 95 |
| CHANGE_UNARY_OPERATOR | 91 |
| SAME_FUNCTION_SWAP_ARGS | 53 |
| CHANGE_CONSTANT_TYPE | 33 |

Why candidates were dropped:

| Reason | Count |
|---|---|
| kept | 3165 |
| no_parse | 1648 |
| function_size | 604 |
| not_fetched | 443 |
| duplicate | 122 |
| not_utf8 | 12 |
| fixed_no_parse | 3 |
| not_in_function | 3 |

### Record fields

id, project, project_url, commit_sha, parent_sha, file_path, qualname (dotted:
Class.method, function, or outer.inner for nested functions), function_start (first line
of the function in the file, decorators included), function_code (the exact source lines
of the buggy function), bug_line (file line number of the buggy line), buggy_line_text and
fixed_line_text (stripped), sstub_pattern, commit_message (first line, at most 200
characters), fixed_function_code (the function with the fixed line substituted).

## humanevalfix.jsonl

Outside test of the bug finder; never trained on. Source: the Python part of
bigcode/humanevalpack (MIT license), from Muennighoff et al., "OctoPack: Instruction Tuning
Code Large Language Models" (2023), built on OpenAI's HumanEval (MIT license). 164
functions, each with one bug written by a person. Made by
training/review_data/humanevalfix.py: each task gives a buggy record (right when a reported
line is one of `accept_lines`, the lines that differ from the correct solution, or the lines
around the gap when the bug is missing code) and a clean record (the correct solution,
which should get no findings). 328 records, split "external".

## How tssb_bugs.jsonl is used in training

training/review_data/build.py keeps only the patterns whose bug is visible in the function
itself (CHANGE_BINARY_OPERATOR, CHANGE_BINARY_OPERAND, CHANGE_UNARY_OPERATOR,
CHANGE_IDENTIFIER_USED, CHANGE_BOOLEAN_LITERAL, SAME_FUNCTION_SWAP_ARGS, MORE_SPECIFIC_IF,
LESS_SPECIFIC_IF) and only fixes that change code tokens on the line (not only a string,
comment or doctest): 1,081 of the 3,165 records.
