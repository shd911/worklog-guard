# worklog-guard

**A verbatim, git-committed worklog for Claude Code, plus an idle watch that counts only named
commits as work.**

Not a memory system. Nothing is summarised, embedded or sent anywhere: turns are stored word for
word in *your* repository, trimmed only by length and always with a visible marker.

*Русская версия — ниже.*

---

## Honest comparison first

Claude Code already has continuity features, and two thirds of what this plugin does overlaps
with them. Here is what does not:

| | Auto Memory (built in) | claude-mem / mem0 / similar | worklog-guard |
|---|---|---|---|
| what is stored | model-written notes | compressed summaries, embeddings | **the turns themselves, verbatim** |
| who interprets | the model | the model + an API call | **nobody** |
| where it lives | `~/.claude`, loaded whole at start | `~/.claude`, SQLite, vector DB, cloud | **your repo, committed, diffable, reviewable** |
| survives `~/.claude` wipe / new machine | no | no | **yes — it is in git** |
| external deps | none | API key, DB, sometimes network | **git + python3** |
| idle detection | none | none | **yes: hours since a *named* commit** |

**`--resume` and `--continue` do restore a transcript** — if you remember to use them, on the
same machine, for that one session. This plugin is for the other cases: a fresh session, a
different machine, a colleague reading what happened, or an audit six months later asking what
exactly was said and when.

**Use Auto Memory** if you want the model to remember conclusions. **Use this** if you want an
unedited record of what was actually said, living where your code lives.

## What it does

| hook | what happens |
|---|---|
| `Stop` | the last exchange (your prompt + the final reply) is appended to `docs/worklog/YYYY-MM-DD.md` and committed — **only that directory**, never your other changes |
| `SessionStart` | the last N turns are printed into the new session's context, so it starts from what is already done |
| `UserPromptSubmit` | one line: how long since real work landed, and whether the worklog is still being written |

**What counts as work:** only *named* commits. Automatic snapshots, merges and the worklog's own
commits are excluded — a repo with a "snapshot every 10 minutes" job looks alive around the clock
while nothing is happening. That exact mistake hid eight hours of idling before this rule existed.

## Install

```
/plugin marketplace add shd911/worklog-guard
/plugin install worklog-guard@shd911-tools
```

Nothing else is required: git and python3 only. No database, no API keys, no network.

## Configure (optional)

Create `.claude/worklog.json` in your project:

```json
{
  "dir": "docs/worklog",
  "turns_in_tail": 6,
  "commit": true,
  "lang": "en",
  "idle_threshold_hours": 2,
  "task_source": "",
  "work_processes": []
}
```

| key | meaning |
|---|---|
| `dir` | where the worklog lives |
| `turns_in_tail` | how many past turns are fed into a new session |
| `commit` | commit the worklog automatically (scoped to `dir`) |
| `lang` | `en` or `ru` — language of the hook output |
| `idle_threshold_hours` | when the idle line gets a `!` |
| `task_source` | shell command printing a number at the end (e.g. `grep -c '^- \[ \]' TODO.md`) — shown only while work is stalled |
| `work_processes` | `pgrep -f` patterns for long jobs that count as work in progress; write them as `[m]y_job.py` so pgrep does not match its own search |

## Design rules

Three, and each was paid for with a real failure:

1. **A hook never breaks the turn.** Every exception is swallowed, exit code is always 0. A
   worklog is a convenience layer, not a precondition for working.
2. **An empty parse erases nothing.** If neither prompt nor reply could be extracted, nothing is
   written — but the reason goes to `.claude/worklog-diag.log`. "Nothing happened" and "the
   parser broke" must never look alike.
3. **Silence must be provable.** No git, no commits, no worklog — printed as `NOT CHECKED`, not
   as calm. A watchdog that never ran and a watchdog that sees quiet look identical from the
   outside, and only one of them is good news.

## What it does not do

- does not send anything anywhere — everything stays in your repo;
- does not summarise or interpret your work — it stores turns verbatim (trimmed by length only);
- does not decide what to do next — it only shows that nothing has been done for a while.

Trimming is by character budget: 3500 for a reply, 700 for a prompt, 9000 for the whole startup
tail. Long outputs are cut with a visible marker, never silently.

## License

MIT

---

# worklog-guard (по-русски)

Плагин для Claude Code: **каждый ответ ложится файлом в ваш репозиторий**, а при старте новой
сессии несколько последних ходов подаются обратно в контекст. Плюс сторож простоя — одна строка
о том, сколько времени работа не двигалась.

## Чем это НЕ является

Не система памяти. Ничего не пересказывается, не сжимается и никуда не отправляется — ходы лежат
дословно в **вашем** репозитории, обрезанные только по длине и всегда с видимой пометкой.

`--resume` и `--continue` действительно поднимают транскрипт — если вы о них вспомнили, на той же
машине, для той самой сессии. Плагин — про остальные случаи: новая сессия, другая машина, коллега,
читающий что происходило, и аудит через полгода с вопросом «что именно и когда было сказано».

Auto Memory нужна, чтобы модель помнила ВЫВОДЫ. Этот плагин — чтобы существовала неотредактированная
запись того, что было сказано, и лежала там же, где код.

| | Auto Memory | claude-mem / mem0 | worklog-guard |
|---|---|---|---|
| что хранится | заметки модели | сжатые выжимки, эмбеддинги | **сами ходы, дословно** |
| кто интерпретирует | модель | модель + вызов API | **никто** |
| где живёт | `~/.claude` | `~/.claude`, SQLite, вектор, облако | **ваш репозиторий: коммит, дифф, ревью** |
| переживает чистку `~/.claude` | нет | нет | **да, это git** |
| зависимости | нет | ключ API, БД, иногда сеть | **git + python3** |
| простой | не видит | не видит | **часы без ИМЕНОВАННОГО коммита** |

## Что делает

| хук | что происходит |
|---|---|
| `Stop` | последний ход (ваш промпт + финальный ответ) дописывается в `docs/worklog/ГГГГ-ММ-ДД.md` и коммитится — **только этот каталог**, чужие правки не уезжают |
| `SessionStart` | последние N ходов печатаются в контекст новой сессии |
| `UserPromptSubmit` | одна строка: сколько часов без работы и пишется ли журнал |

**Что считается работой:** только именованные коммиты. Авто-снапшоты, merge и коммиты самого
журнала не в счёт — репозиторий со «снапшотом каждые десять минут» выглядит живым круглосуточно,
пока не делается ничего. Именно так однажды спрятались восемь часов простоя.

## Установка

```
/plugin marketplace add shd911/worklog-guard
/plugin install worklog-guard@shd911-tools
```

Нужны только git и python3. Ни базы, ни ключей, ни сети.

## Настройка (необязательная)

`.claude/worklog.json` в корне проекта — ключи те же, что в английской таблице выше;
`"lang": "ru"` переключает язык вывода хуков.

## Правила, по которым он написан

1. **Хук не вправе ломать ход** — любое исключение гасится, код возврата всегда 0.
2. **Пустой разбор ничего не стирает** — но причина пишется в `.claude/worklog-diag.log`:
   «ничего не было» и «разборщик сломался» не должны выглядеть одинаково.
3. **Молчание должно быть доказуемым** — «нет git», «нет коммитов», «нет журнала» печатаются как
   `NOT CHECKED`, а не как спокойствие.

## Чего он не делает

Никуда ничего не отправляет; не пересказывает и не интерпретирует работу — хранит ходы дословно,
обрезая только по длине и всегда с видимой пометкой; не решает за вас, что делать дальше.
