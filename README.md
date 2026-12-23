# PayFair

A compensation and rewards tool that sits on top of an HRIS. The rewards team runs salary reviews, bonuses, long-term incentives and off-cycle requests with function heads, and every proposal is checked against statutory minimums, the pay structure and pay equity before it can be approved. Portfolio project. All data is synthetic.

## What it does

The landing page explains the product: the cycles it runs, the guardrails on every proposal, the statutory rule pack and the three user roles. Sign in from the top right and pick a role to try.

**For the rewards team (admin)**
- **Home:** a short to-do list (compliance budgets to approve, budgets waiting, late budgets, drafts, requests), cycles in progress, and a few headline numbers. Each to-do links straight to the place to act
- **Cycles:** salary reviews, bonuses and long-term incentives in one list, filterable by type, status and year. New cycles are set up in three steps. Each cycle page has a stage tracker, a "Next step" banner that says what to do now, and tabs: Overview, Budgets, Compliance, Calibration and Settings
  - **Salary review:** merit, promotion and correction against a guideline matrix by rating and compa-ratio
  - **Bonus:** budget as a share of target bonus, a company factor, rating multipliers and proration for people who joined during the performance year
  - **Long-term incentive:** grant targets by grade as a share of fixed pay, rating multipliers and a vesting schedule
  - Award guidelines are scaled per budget so paying everyone at guideline uses exactly the budget
- **Compliance inside the cycle:** new pay is checked against every minimum wage in force in the 12 months after the effective date, including announced rates. Anyone who would fall short gets a statutory top-up into basic pay, funded from a separate compliance budget the rewards team approves. Approving a budget with unfunded top-ups, or applying the cycle, is blocked. Warning-level rules (India's 50% wage definition, Saudi Nitaqat) are shown grouped, with the cost-neutral fix, but do not block. The gender pay gap before and after the cycle is shown by country, with EU grades at 5% or more flagged
- **Calibration (cycle tab):** average proposal against guideline by rating and compa-ratio band, functions side by side, and outliers more than 2 points (25 for awards) from guideline
- **Off-cycle requests:** promotions, market adjustments and retention raises raised by function heads or the rewards team. Each shows the new compa-ratio, range position and any statutory shortfall. Requests that would leave someone under a minimum cannot be approved. Rejections need a note. Approval writes to pay and pay history
- **Letters:** printable increase, bonus and grant letters per person, per budget or per cycle, as drafts once a budget is approved and final once applied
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
- **Pay model:** for each country, PayFair fits log fixed pay against log role points, function and location (outliers trimmed). It shows the fit, the pay line, function and location differences, and the grade ranges the line implies
- **Pay ranges are optional.** Uploaded ranges are always used. Where a country has none, the modelled range fills in, so compa-ratios and range cases still work. Uploaded midpoints more than 10% off the pay line are flagged
- **Data readiness:** after an upload, a checklist of what is in place, what was estimated and what would sharpen the analysis, with links to fix each item
- One filter bar on every page that has data: Region, Country, Function and Grade, plus filters specific to the page (status, type, search). Filters carry across pages, and each list says what is filtered with one click to clear
- Every table sorts by any column. Long lists sort on the server so the order covers every page
- Every list says how many records are on screen, the total before filters, which filters are applied and the page, with one click to clear them. Screens driven by the filter bar also show how many people the filters match
- **Insights:** compa-ratio spread, pay against performance, position in range by country, time since last increase, grade differentials, pay mix, compa-ratio by tenure, annual increase history
- **Pay equity:** like-for-like gender gap with 95% range, EU Pay Transparency Directive flags, compa-ratio by gender and grade, last increase by rating and gender, promotion rates, compa-ratio by any other group
- **Budgets:** create a cycle with a total budget, one % everywhere or a % per country, with a preview. Rescale, delete, set budget % by function and country, assign owners, edit the guideline matrix or plan, approve or return budgets, review checks, then close and apply. Salary reviews write into pay and pay history; bonuses and grants write award records shown on each profile
- **Data:** download the base data as stored (employees, pay history, uploaded and modelled ranges, role profiles, exchange rates, rules), import employees, ranges and history, and read the audit log

**For function heads**
- One budget per country for their function in each open cycle, with the due date. The worksheet filters by grade, BU, location, rating and status, groups people with subtotals, shows each person's guideline, and recalculates the budget live. Salary reviews take merit, promotion and correction percentages and show any statutory top-up; bonuses and grants take a % of target. Submission over budget is blocked
- They raise off-cycle requests for people in their function and see the decision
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

The demo opens with four cycles: Annual bonus 2025-26 and Long-term incentive grant 2026 (applied), Annual review 2027 (open: Technology has submitted, Sales India is in draft, the rest have not started, and the compliance budget is waiting for approval) and Annual bonus 2026-27 (draft). Five off-cycle requests cover approved, rejected, waiting and blocked.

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
- One pool per country and function per cycle. No separate promotion or correction budgets, and no manager-level split below function heads
- Statutory top-ups use announced rates known on the day the cycle is checked. A rate announced later needs the compliance budget re-approved
- Bonus targets come from the variable pay field. LTI grants are recorded as a value at grant; share prices, units and forfeiture are not modelled
- Off-cycle requests have no budget of their own; the year's approved total is shown
- Fonts: Instrument Sans, self-hosted under the SIL Open Font License (see `static/fonts`)

## Roadmap

1. API connector for one HRIS
2. Rule editor with maker-checker approval
3. Full state minimum wage coverage for India and the US
4. Separate promotion and equity budgets, and manager-level allocation under function heads
5. Email reminders for late budgets and letters sent from the app
6. Budget simulator: cost to close breaches, range gaps and parity cases
