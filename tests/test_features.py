"""WealthFlow browser tests: feature."""
import json, math, datetime
from harness import *

with sync_playwright() as p:
    browser = launch_browser(p)

    # ================= #4 two devices + Drive =================
    A, pa = new_device(browser)
    pa.click('#demoBanner button'); confirm(pa); settle(pa, 400)
    add_account(pa, 'Revolut', 1000)
    settle(pa)
    check('A: Drive has 1 account', drive_db() and len(drive_db()['accounts']) == 1)
    B, pb = new_device(browser)
    check('B: new device pulls Drive data', st(pb, "state.accounts.length === 1 && !state.isSampleData"))
    add_expense(pa, 10, 'Revolut', 'coffee A')
    settle(pa)
    add_expense(pb, 20, 'Revolut', 'lunch B')     # B is stale -> conflict -> merge
    settle(pb, 2500)
    d = drive_db()
    notes = sorted(t['note'] for t in d['transactions'])
    check('conflict detected and merged', DRIVE['conflicts'] >= 1 and notes == ['coffee A', 'lunch B'], (DRIVE['conflicts'], notes))
    check('B balance after merge = 970', abs(bal(pb, 'Revolut') - 970) < 1e-9, bal(pb, 'Revolut'))
    check('Drive balance = 970', abs(d['accounts'][0]['balance'] - 970) < 1e-9)
    pa.reload(); pa.wait_for_timeout(900)
    check('A after reopening sees both entries', st(pa, "state.transactions.length") == 2 and abs(bal(pa, 'Revolut') - 970) < 1e-9)
    # deletion on A survives B's stale edit
    lunch = st(pa, "state.transactions.find(t => t.note === 'lunch B').id")
    pa.evaluate(f"deleteTransaction('{lunch}')"); settle(pa)
    add_expense(pb, 5, 'Revolut', 'snack B'); settle(pb, 2500)
    notesB = sorted(st(pb, "state.transactions.map(t => t.note)"))
    check('deleted entry stays deleted after merge', notesB == ['coffee A', 'snack B'] and abs(bal(pb, 'Revolut') - 985) < 1e-9, (notesB, bal(pb, 'Revolut')))
    # balance-only edit (no adjustment) on A wins
    pa.reload(); pa.wait_for_timeout(900)
    pa.evaluate("openAccountModal(encArg(state.accounts[0].id))")
    pa.fill('#accBalance', '2000'); pa.uncheck('#accRecordAdjustment'); pa.click('#accountForm button[type=submit]'); settle(pa)
    add_expense(pb, 1, 'Revolut', 'gum B'); settle(pb, 2500)
    check('starting-balance fix on A merges into B', abs(bal(pb, 'Revolut') - 1999) < 1e-9, bal(pb, 'Revolut'))
    # Start Fresh on A (new epoch) beats B's stale copy
    pa.reload(); pa.wait_for_timeout(900)
    snaps_before = len(DRIVE['snapshots'])
    pa.click('#settingsBtn'); pa.click('#settingsModal button:has-text("Start Fresh")'); confirm(pa); settle(pa)
    check('Start Fresh keeps a before-change snapshot', any(k == 'before-change' for k, _ in DRIVE['snapshots'][snaps_before:]))
    add_expense(pb, 3, 'Revolut', 'late B'); settle(pb, 2500)
    check('newer Start Fresh wins over stale device', st(pb, "state.accounts.length") == 0 and len(drive_db()['accounts']) == 0)
    A.close(); B.close()

    # ================= main local device: features =================
    c, page = new_device(browser, gas=False)
    page.click('#demoBanner button'); confirm(page)
    page.evaluate("seedSampleData(true); state.isSampleData = false; saveDatabaseToStorage({markSample:false}); renderAll();")
    page.wait_for_timeout(200)

    # --- #1 market value change keeps history ---
    etf_id = acc_id(page, 'VWCE Portfolio')
    yesterday = st(page, "addDaysISO(todayISO(), -1)")
    before = st(page, f"computeAccountSeries('{etf_id}', ['{yesterday}'])[0]")
    page.evaluate(f"openAccountModal(encArg('{etf_id}'))")
    page.fill('#accBalance', '16000')
    check('adjustment option appears with amount', page.is_visible('#accAdjustGroup') and '+€1,050.00' in page.inner_text('#accAdjustLabel'), page.inner_text('#accAdjustLabel'))
    page.click('#accountForm button[type=submit]'); page.wait_for_timeout(150)
    adj = st(page, "state.transactions.find(t => t.type === 'adjustment')")
    check('market value change recorded today', adj and adj['amount'] == 1050 and adj['date'] == st(page, "todayISO()") and adj['category'] == 'Market value')
    check('history before today unchanged', abs(st(page, f"computeAccountSeries('{etf_id}', ['{yesterday}'])[0]") - before) < 1e-9)
    check('adjustment not counted as income', st(page, "getTimeframeData('1M').totalIncome") == st(page, "state.transactions.filter(t => t.type==='income' && t.date >= getTimeframeData('1M').buckets[0].startISO).reduce((s,t)=>s+t.amount,0)"))
    page.evaluate("switchView('transactions')"); page.select_option('#txFilterType', 'adjustment'); page.wait_for_timeout(100)
    check('ledger shows adjustment with sign', '+€1,050.00' in page.inner_text('#transactionsList'))
    page.click('#transactionsList .tx-row')
    check('adjustment opens in its own edit mode', page.inner_text('#txModalTitle') == 'Edit Adjustment' and page.is_visible('#txAdjDirGroup') and not page.is_visible('#txTypeSwitcher'))
    page.click('button.adjdir-btn[data-dir="-1"]'); page.fill('#txAmount', '200'); page.click('#txSubmitBtn'); page.wait_for_timeout(120)
    check('adjustment edited to a loss', abs(bal(page, 'VWCE Portfolio') - (14950 - 200)) < 1e-9, bal(page, 'VWCE Portfolio'))
    page.click('#txFilterClearBtn'); page.wait_for_timeout(80)

    # --- #2 archive ---
    page.evaluate("switchView('accounts')"); page.wait_for_timeout(100)
    page.click('#investAccountsList [aria-label="Archive account"]'); confirm(page)
    check('archived account leaves lists', st(page, "getActiveAccounts().length") == 2 and page.is_visible('#archivedAccountsSection'))
    page.evaluate("openTransactionModal('transfer')")
    check('archived account not in pickers', 'VWCE' not in page.inner_text('#txToAccount'))
    page.keyboard.press('Escape')
    check('archived still counted in net worth', abs(st(page, "getWealthTotals().total") - st(page, "state.accounts.reduce((s,a)=>s+a.balance,0)")) < 1e-6)
    page.click('#archivedAccountsSection summary')
    page.click('#archivedAccountsList button:has-text("Restore")'); page.wait_for_timeout(100)
    check('restore archived account', st(page, "getActiveAccounts().length") == 3)

    # --- #12 account detail ---
    page.evaluate("switchView('overview')"); page.wait_for_timeout(150)
    page.click('#overviewAccountsList button:has-text("Revolut")')
    check('account detail opens', page.is_visible('#accountDetailModal') and page.inner_text('#adName') == 'Revolut' and st(page, "!!charts.accountDetail"))
    page.screenshot(path=shot('20_account_detail.png'))
    check('detail lists entries', st(page, "document.querySelectorAll('#adEntries .tx-row').length") > 5)
    page.click('#adEntries .tx-row')
    check('entry editable from detail (sheet on top)', page.is_visible('#txModal'))
    page.keyboard.press('Escape')
    page.click('#adActions button:has-text("All entries")'); page.wait_for_timeout(150)
    check('All entries opens ledger filtered by account', st(page, "state.activeView") == 'transactions' and st(page, "state.txFilterAccount") == acc_id(page, 'Revolut') and not page.is_visible('#accountDetailModal'))

    # --- #5 back button ---
    page.go_back(); page.wait_for_timeout(250)
    check('back from Ledger goes Home', st(page, "state.activeView") == 'overview' and page.url.startswith(BASE))
    page.click('#settingsBtn'); page.go_back(); page.wait_for_timeout(250)
    check('back closes settings sheet', not page.is_visible('#settingsModal') and page.url.startswith(BASE))
    page.evaluate("openTransactionModal('expense')"); page.click('#txDateBtn')
    page.go_back(); page.wait_for_timeout(250)
    check('back closes calendar only', not page.is_visible('#datePickerModal') and page.is_visible('#txModal'))
    page.go_back(); page.wait_for_timeout(250)
    check('back then closes entry sheet', not page.is_visible('#txModal') and page.url.startswith(BASE))
    page.click('#settingsBtn'); page.keyboard.press('Escape'); page.wait_for_timeout(200)
    page.evaluate("switchView('analytics')"); page.wait_for_timeout(100)
    page.go_back(); page.wait_for_timeout(250)
    check('UI-closed sheet leaves no extra back step', st(page, "state.activeView") == 'overview')

    # --- #17 calculator ---
    page.evaluate("openTransactionModal('expense')")
    page.fill('#txAmount', '12.5')
    page.click('#txCalcRow button[aria-label="Plus"]')
    page.keyboard.type('3,2')
    check('calculator preview', page.inner_text('#txCalcPreview') == '= €15.70', page.inner_text('#txCalcPreview'))
    page.fill('#txNote', 'calc test')
    page.click('#txSubmitBtn'); page.wait_for_timeout(120)
    check('calculated amount saved', st(page, "state.transactions.find(t => t.note === 'calc test').amount") == 15.7)
    check('evaluator cases', st(page, "[evaluateAmountExpression('3x4.50'), evaluateAmountExpression('100/4'), evaluateAmountExpression('(2+3)*2'), evaluateAmountExpression('5+'), evaluateAmountExpression('abc')].map(v => Number.isNaN(v) ? 'NaN' : v)") == [13.5, 25, 10, 'NaN', 'NaN'])

    # --- #9 merchant memory ---
    page.evaluate("openTransactionModal('expense')")
    page.select_option('#txAccount', acc_id(page, 'Revolut'))
    page.evaluate("txFormTouched.account = false")
    page.fill('#txNote', 'Iliad mobile'); page.dispatch_event('#txNote', 'input'); page.wait_for_timeout(80)
    check('merchant memory picks category + account', st(page, "state.selectedCategory") == 'Utilities' and page.input_value('#txAccount') == acc_id(page, 'UniCredit') and page.is_visible('#txAutoFillHint'))
    check('note suggestions offered', st(page, "document.querySelectorAll('#txNoteSuggestions option').length") >= 5)
    page.keyboard.press('Escape')
    page.evaluate("openTransactionModal('expense')")
    page.click('#txCategoryPills button:has-text("Shopping")')
    page.fill('#txNote', 'Iliad mobile'); page.dispatch_event('#txNote', 'input')
    check('manual category choice is not overridden', st(page, "state.selectedCategory") == 'Shopping')
    page.keyboard.press('Escape')

    # --- #8 duplicate ---
    page.evaluate("switchView('transactions')"); page.fill('#txSearchInput', 'Trattoria'); page.wait_for_timeout(80)
    n0 = st(page, "state.transactions.length")
    page.click('#transactionsList .tx-row'); page.click('#txDuplicateBtn')
    check('duplicate switches to new-entry copy', page.inner_text('#txModalTitle') == 'New Entry (copy)' and page.inner_text('#txDateLabel') == 'Today' and page.input_value('#txAmount') == '42.50')
    page.click('#txSubmitBtn'); page.wait_for_timeout(120)
    check('duplicate saved as a new entry', st(page, "state.transactions.length") == n0 + 1)

    # --- #10 ledger grouping, filters, amount search ---
    page.fill('#txSearchInput', ''); page.dispatch_event('#txSearchInput', 'input'); page.wait_for_timeout(80)
    check('ledger grouped by day', 'TODAY' in page.inner_text('#transactionsList').upper())
    page.fill('#txSearchInput', '42,5'); page.dispatch_event('#txSearchInput', 'input'); page.wait_for_timeout(80)
    check('amount search (comma ok)', st(page, "getFilteredTransactions().length") >= 6 and st(page, "getFilteredTransactions().every(t => t.amount === 42.5)"))
    page.click('#txFilterClearBtn'); page.wait_for_timeout(80)
    page.select_option('#txFilterCategory', 'Groceries'); page.wait_for_timeout(80)
    check('category filter', st(page, "getFilteredTransactions().every(t => t.category === 'Groceries')") and st(page, "getFilteredTransactions().length") > 5)
    month_start = st(page, "todayISO().slice(0,8) + '01'")
    page.click('#txFilterFromBtn'); page.click(f'#dpBody button[data-iso="{month_start}"]'); page.wait_for_timeout(80)
    check('date filter', st(page, f"getFilteredTransactions().every(t => t.date >= '{month_start}')") and page.is_visible('#txFilterClearBtn'))
    page.screenshot(path=shot('21_ledger.png'), full_page=True)
    page.click('#txFilterClearBtn'); page.wait_for_timeout(80)
    check('clear resets filters', st(page, "state.txFilterCategory === 'all' && !state.txFilterFrom") and not page.is_visible('#txFilterClearBtn'))

    # --- #11 category -> ledger ---
    page.evaluate("switchView('overview'); setMonthlySubView('categories')"); page.wait_for_timeout(150)
    page.click('#monthlyCatList [role=button]:has-text("Groceries")'); page.wait_for_timeout(150)
    check('category tap opens filtered ledger', st(page, "state.activeView") == 'transactions' and st(page, "state.txFilterCategory") == 'Groceries' and st(page, "state.txFilterFrom") == month_start)
    page.evaluate("switchView('overview'); setMonthlySubView('flow')"); page.wait_for_timeout(100)

    # --- #15 budgets ---
    check('budgets card shows demo budgets', 'Groceries' in page.inner_text('#budgetsBody') and 'Total' in page.inner_text('#budgetsBody'))
    page.evaluate("openBudgetModal()")
    page.fill('#budgetList [data-budget-cat="Groceries"]', '50')
    page.fill('#budgetList [data-budget-cat="Health"]', '80')
    page.click('button:has-text("Save Budgets")'); page.wait_for_timeout(120)
    check('budgets saved', st(page, "state.budgets.Groceries === 50 && state.budgets.Health === 80"))
    spent = st(page, "getMonthSpendByCategory(todayISO().slice(0,7)).Groceries || 0")
    check('over-budget shown', ('over' in page.inner_text('#budgetsBody')) == (spent > 50), (spent, page.inner_text('#budgetsBody')[:200]))
    page.screenshot(path=shot('22_overview_budgets.png'), full_page=True)

    # ================= Daily interest =================
    page.evaluate("state.accounts.find(a => a.name === 'Revolut').archived = true; renderAll();")
    start = st(page, "addDaysISO(todayISO(), -21)")
    today = st(page, "todayISO()")
    add_account(page, 'Revolut Savings', 7000)
    sav = acc_id(page, 'Revolut Savings')
    mid = st(page, "addDaysISO(todayISO(), -10)")
    # an expense in the middle of the period
    page.evaluate(f"""(() => {{
      state.transactions.push({{ id: 'mid_exp', type: 'expense', amount: 1500, date: '{mid}', category: 'Travel', note: 'Flights', accountId: '{sav}', fromAccountId: null, toAccountId: null, updatedAt: nowISO() }});
      state.accounts.find(a => a.id === '{sav}').balance = 5500;
      saveDatabaseToStorage({{}}); renderAll();
    }})()""")
    page.evaluate(f"openAccountModal(encArg('{sav}'))")
    page.check('#accInterestEnabled')
    check('Revolut tiers prefilled', st(page, "JSON.stringify(accInterestDraft.tiers)") == json.dumps([{"upTo": 6000, "rate": 2.5}, {"upTo": None, "rate": 1.25}], separators=(',', ':')))
    check('interest preview shown', 'a day' in page.inner_text('#accInterestPreview'))
    page.screenshot(path=shot('23_interest_form.png'), full_page=False)
    page.evaluate(f"accInterestDraft.startDate = '{start}'")
    page.click('#accountForm button[type=submit]'); page.wait_for_timeout(300)

    # Reference model in Python (same rules: end-of-day balance, credited next day, tiered, /365, cents)
    def round_cents(x):
        return math.floor(x * 100 + 0.5) / 100
    def daily(b):
        if b <= 0: return 0
        y = min(b, 6000) * 2.5 / 100 + max(0, b - 6000) * 1.25 / 100
        return y / 365
    def add_days(iso, n):
        return (datetime.date.fromisoformat(iso) + datetime.timedelta(days=n)).isoformat()
    bal_now = 5500.0
    effects = [(mid, -1500.0)]
    d = start; accrued = 0.0; per_month = {}
    while d < today:
        future = sum(v for (dt, v) in effects if dt > d)
        eod = bal_now - future + accrued
        x = round_cents(daily(eod))
        if x > 0:
            cd = add_days(d, 1)
            accrued = round_cents(accrued + x)
            per_month[cd[:7]] = round_cents(per_month.get(cd[:7], 0) + x)
        d = add_days(d, 1)
    got = st(page, f"state.transactions.filter(t => t.auto === 'interest' && t.accountId === '{sav}').map(t => [t.date.slice(0,7), t.amount, t.category])")
    exp = sorted([[k, v, 'Interest'] for k, v in per_month.items()])
    check('interest entries match reference (per month)', sorted(got) == exp, (sorted(got), exp))
    check('balance includes interest', abs(bal(page, 'Revolut Savings') - round_cents(5500 + accrued)) < 1e-9, (bal(page, 'Revolut Savings'), 5500 + accrued))
    check('last accrued = yesterday', st(page, f"getAccountById('{sav}').interest.lastAccruedDate") == st(page, "addDaysISO(todayISO(), -1)"))
    n_int = len(got)
    page.evaluate("runDailyAutomations()")
    check('running again adds nothing', len(st(page, "state.transactions.filter(t => t.auto === 'interest')")) == n_int and abs(bal(page, 'Revolut Savings') - round_cents(5500 + accrued)) < 1e-9)
    check('interest counts as income in Interest category', st(page, "state.categories.income.some(c => c.name === 'Interest')"))
    page.reload(); page.wait_for_timeout(700)
    check('reload does not double interest', abs(bal(page, 'Revolut Savings') - round_cents(5500 + accrued)) < 1e-9)

    # tomorrow: one more day credited into the same month entry (or a new month)
    tomorrow = datetime.date.fromisoformat(today) + datetime.timedelta(days=1)
    page.clock.set_system_time(datetime.datetime(tomorrow.year, tomorrow.month, tomorrow.day, 9, 0, 0))
    page.evaluate("runDailyAutomations()")
    eod_today = round_cents(5500 + accrued)
    expected_next = round_cents(daily(eod_today))
    check('next day credits one more day', abs(bal(page, 'Revolut Savings') - round_cents(eod_today + expected_next)) < 1e-9, (bal(page, 'Revolut Savings'), eod_today, expected_next))
    check('still one entry per month', len(st(page, "state.transactions.filter(t => t.auto === 'interest')")) == len(set([k for k in per_month] + [tomorrow.isoformat()[:7]])))
    page.evaluate(f"openAccountDetail(encArg('{sav}'))"); page.wait_for_timeout(150)
    check('detail shows interest line', '2.5%' in page.inner_text('#adInterest'))
    page.screenshot(path=shot('24_detail_interest.png'))
    c.close()

    # ================= tiers check against the user's example =================
    c2, p2 = new_device(browser, gas=False)
    vals = st(p2, "[6000, 10000, 3000].map(b => dailyInterestFor(b, sanitizeInterest({enabled:true, tiers:[{upTo:6000, rate:2.5},{upTo:null, rate:1.25}]})))")
    check('tier math: 6000→150/365, 10000→(150+50)/365, 3000→75/365', all(abs(a - b) < 1e-12 for a, b in zip(vals, [150/365, 200/365, 75/365])), vals)
    c2.close()
    browser.close()

finish('feature')
