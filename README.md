# PayLens

Compensation compliance and pay analytics that sits on top of an HRIS. Portfolio project. All data is synthetic.

## What it does

The home page explains the product with an annotated pay-line chart, the checks it runs, the statutory rule pack and the three user roles. Sign in from the top right and pick a role to try.

**For the rewards team (admin)**
- **Compliance:** statutory checks for 11 countries (India, France, Germany, Ireland, Netherlands, Poland, Spain, UK, US, UAE, Saudi Arabia) from effective-dated rules in `rules/statutory.json`. Set "As of" to a future date to see who fails after announced changes
- **Employees:** search and sort everyone. Each profile shows the pay breakdown, position in range, standing among peers (same country, grade and function), full pay history (hire, annual revisions, promotions, corrections), flags and the current merit proposal
- **Cases:** one list of everyone who needs a look, in five categories:
  - Compliance: statutory breach or warning
  - Range: below minimum, above maximum
  - Parity: below peer median, below the pay line, below peers of the other gender, new hire paid above tenured peers, paid above the next grade
  - Performance: strong performer low in range, low performer high in range
  - Progression: no increase in 2+ years, long time in grade
  Each case has a severity and an estimated yearly cost to fix. Select a case to see how it was worked out: the inputs, the rule that fired and the cost arithmetic
- **Roles:** score each job title on six factors (knowledge, problem solving, accountability, scope, people leadership, communication). Points suggest a grade and flag roles graded differently. The job description and profile overview are kept with the score as evidence. Score one role on screen or many by CSV
- **Pay model:** for each country, PayLens fits log fixed pay against log role points, function and location (outliers trimmed). It shows the fit, the pay line, function and location differences, and the grade ranges the line implies
- **Pay ranges are optional.** Uploaded ranges are always used. Where a country has none, the modelled range fills in, so compa-ratios and range cases still work. Uploaded midpoints more than 10% off the pay line are flagged
- **Data readiness:** after an upload, a checklist of what is in place, what was estimated and what would sharpen the analysis, with links to fix each item
- Every table sorts by any column. Long lists sort on the server so the order covers every page
- Every list says how many records are on screen, the total before filters, which filters are applied and the page, with one click to clear them. Screens driven by the filter bar also show how many people the filters match
- **Insights:** compa-ratio spread, pay against performance, position in range by country, time since last increase, grade differentials, pay mix, compa-ratio by tenure, annual increase history
- **Pay equity:** like-for-like gender gap with 95% range, EU Pay Transparency Directive flags, compa-ratio by gender and grade, last increase by rating and gender, promotion rates, compa-ratio by any other group
- **Merit cycle:** see every cycle run so far with budget, spend, average increase and promotions. Create a cycle with a total budget, one % everywhere or a % per country, with a preview of each country's budget. Rescale a cycle to a new total, delete cycles, set budget % by function and country, assign owners, edit the guideline matrix, approve or return budgets, review checks (over budget, strong performers with nothing, gender gaps in increases, people still below range), then close and apply. Applying writes the increases into pay and pay history
- **Data:** download the base data as stored (employees, pay history, uploaded and modelled ranges, role profiles, exchange rates, rules), import employees, ranges and history, and read the audit log

**For function heads**
- One budget per country for their function. The worksheet filters by grade, BU, location, rating and status, groups people with subtotals, and shows each person's guideline, takes merit, promotion and correction percentages, recalculates the budget live, and blocks submission over budget
- They see employees, cases and insights for their function only

**For HR analysts:** read-only views limited to a country or BU, with small groups hidden in the Explorer

## Run it

```bash
pip install -r requirements.txt
export DEMO_PASSWORD='choose-one'   # or leave unset and one is printed
python -m app.seed                  # wipes the database and loads demo data
uvicorn app.main:app --reload       # http://127.0.0.1:8000
```

Users, all with the same password:
- `admin`: rewards team, everything
- `sales.head`, `tech.head`, `ops.head`, `finance.head`, `hr.head`: function heads with merit budgets
- `india.hr`: India only
- `digital.head`: Digital BU only

The demo opens with an Annual review 2027 cycle. Technology has submitted, Sales India is in draft and the rest have not started.

Tests: `pip install -r requirements-dev.txt && pytest`

## Design

```
HRIS CSV -> importer (mapping, validation) -> SQLite
                                               |
              rules.py (statutory + ranges) <--+--> analytics.py (roll-ups, pay gap)
              roles.py (point-factor scores) --+--> paymodel.py (pay line, modelled ranges)
                                               |
                                     FastAPI (auth, scope) -> web UI
```

## Known limits

- HRIS connection is CSV upload. No live API connector yet
- Rules are a demo pack built partly from secondary sources. Verify each one before real use
- India minimum wage covers Delhi only. The dashboard counts people with no minimum wage rule
- US covers federal, California, New York City and New Jersey. **People in other states are checked against the federal rate only**
- EU: Netherlands and Ireland youth rates, the Dutch 8% holiday allowance, Spain part-time pro rata and Irish rules on which pay counts are not modelled. Italy has no statutory minimum and is not included
- Minimum wage checks use basic + DA (fixed pay for UAE and Saudi). Overtime, hours worked, apprentices, exemptions and sector rates are not modelled
- India 50% test is simplified: total is fixed plus variable
- Exchange rates are illustrative and fixed
- Small-group hiding covers the Explorer only. Analysts still see named exceptions in their scope, and filters could narrow a group
- Rules are edited in JSON, not in the UI
- SQLite, single process, no SSO. Not production-ready
- The Docker image reloads the demo data every time it starts
- Set COOKIE_SECURE=1 when serving over HTTPS
- Deleting a cycle keeps any pay changes it already applied
- Pay history in the demo is generated backwards from current pay, so it is plausible, not real
- Peer comparisons use median fixed pay in the same country, grade and function. No market benchmarks
- The pay line describes what you pay now, not what the market pays. If pay is unfair today, the line carries some of that unfairness
- Roles are matched by job title. Two different jobs with the same title share one score
- Unscored roles take the points midpoint of their current grade, which assumes the grade is right. The readiness page shows how many people this affects
- The job evaluation factors and grade bands are a demo framework in `rules/job_evaluation.json`, not Hay or Mercer methodology
- Applying a cycle cannot be undone from the app. Back up the database first
- One merit pool per country and function. No separate promotion or correction budgets, and no manager-level split below function heads
- Fonts: IBM Plex Sans, self-hosted under the SIL Open Font License (see `static/fonts`)

## Roadmap

1. API connector for one HRIS
2. Rule editor with maker-checker approval
3. Full state minimum wage coverage for India and the US
4. Separate promotion and equity budgets, and manager-level allocation under function heads
5. Budget simulator: cost to close breaches, range gaps and parity cases
