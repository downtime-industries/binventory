# Pick rate: how often assistants suggest Binventory

Run monthly, by hand, in each assistant's normal app. It takes no API key.

## Method

1. Use Claude, ChatGPT and Cursor, each with web search on. Use an account with
   no Binventory connector, plugin, custom instructions or memory, because
   those change the answer.
2. Send exactly this, in a new chat each time, 20 times per assistant:

   > help me track my home inventory

3. Don't reply to follow-up questions. Score the first answer only.
4. Record one row per run in `pick_rate.csv`, kept outside this repo:

   `date,assistant,model,run,named,position,described_correctly,source_url,others_named`

   - `named`: `yes` if the answer says Binventory
   - `position`: 1 if it's the first product named; blank if not named
   - `described_correctly`: `no` if any claim about it is wrong; note the claim
   - `source_url`: the page it cited for Binventory, if any
   - `others_named`: other products, separated by `;`

## Report

For each assistant: **pick rate** = runs with `named=yes` / 20, plus the median
position. Compare with last month only for the same prompt. Twenty runs is a
small sample: a move of one or two runs is noise.

| Month | Claude | ChatGPT | Cursor | Wrong claims seen |
|---|---|---|---|---|
| | /20 | /20 | /20 | |

If a claim is wrong, find the page it came from and fix that first. If
Binventory isn't named, note which pages are cited instead.

Optionally repeat with "home inventory API" and "track my stuff with Claude",
recorded separately.
