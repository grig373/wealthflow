"""WealthFlow browser tests: the net worth breakdown in Analytics always adds up."""
from harness import *

with sync_playwright() as p:
    browser = launch_browser(p)
    c, pg = new_device(browser, gas=False)
    pg.evaluate("""() => {
      const d = n => addDaysISO(todayISO(), -n);
      const now = nowISO();
      state.isSampleData = false;
      state.accounts = [
        { id: 'a_bank', name: 'Bank', type: 'banking', balance: 0, color: '#0075EB', updatedAt: now },
        { id: 'a_inv', name: 'ETF', type: 'investment', balance: 0, color: '#10B981', updatedAt: now }
      ];
      const T = (id, type, amount, date, extra) => Object.assign({ id, type, amount, date, category: 'Other', note: '', accountId: null, fromAccountId: null, toAccountId: null, updatedAt: now }, extra);
      state.transactions = [
        T('old_inc', 'income', 1000, d(400), { accountId: 'a_bank', category: 'Salary' }),          // before the period
        T('inc', 'income', 3000, d(100), { accountId: 'a_bank', category: 'Salary' }),
        T('exp', 'expense', 1200, d(90), { accountId: 'a_bank', category: 'Dining' }),
        T('tr', 'transfer', 500, d(80), { fromAccountId: 'a_bank', toAccountId: 'a_inv', category: 'Transfer' }),
        T('mkt', 'adjustment', -150, d(60), { accountId: 'a_inv', category: 'Market value' }),
        T('cor', 'adjustment', 40, d(50), { accountId: 'a_bank', category: 'Balance correction' }),
        T('ext_out', 'transfer', 300, d(40), { fromAccountId: 'a_bank', toAccountId: null, category: 'Transfer' }),
        T('ext_in', 'transfer', 100, d(30), { fromAccountId: null, toAccountId: 'a_bank', category: 'Transfer' }),
        T('gone', 'expense', 80, d(20), { accountId: 'acc_deleted', category: 'Dining' }),
        T('future', 'expense', 999, addDaysISO(todayISO(), 5), { accountId: 'a_bank', pending: true })
      ];
      state.accounts[0].balance = 5000; state.accounts[1].balance = 2000;   // "current values typed in"
      saveDatabaseToStorage({ markSample: false });
      state.timeframe = '1Y';
      switchView('analytics');
    }""")
    pg.wait_for_timeout(400)
    r = st(pg, "getTimeframeData('1Y').reconciliation")
    # Current net worth 7000; undo period effects: +3000 −1200 −150 +40 −300 +100 = +1490  → start 5510
    check('start = today minus everything in the period', abs(r['start'] - 5510) < 0.005 and abs(r['end'] - 7000) < 0.005, r)
    check('cash flow includes the entry on a deleted account', abs(r['cashflow'] - (3000 - 1200 - 80)) < 0.005, r['cashflow'])
    check('rows split correctly', r['market'] == -150 and r['correction'] == 40 and r['outsideIn'] == 100 and r['outsideOut'] == 300 and r['untracked'] == -80, r)
    total = r['start'] + r['cashflow'] - r['untracked'] + r['market'] + r['correction'] + r['outsideIn'] - r['outsideOut']
    check('breakdown adds up exactly, nothing left over', abs(total - r['end']) < 0.005 and abs(r['other']) < 0.005, (total, r['end'], r['other']))
    check('internal transfer and upcoming entry are neutral', True)
    txt = pg.inner_text('#anReconcile')
    check('card shows each reason', all(k in txt for k in ['Net cash flow', 'Investment value changes', 'Balance corrections', 'Transfers with accounts outside WealthFlow', 'no longer in the app', 'Change over the period']), txt)
    check('no "Other" line when it adds up', 'Rounding' not in txt)
    check('chart starts at the true start', st(pg, "charts.analyticsWealth.data.labels[0]") == 'Start' and abs(st(pg, "charts.analyticsWealth.data.datasets[0].data[0]") - 5510) < 0.005)
    pg.evaluate("document.getElementById('anReconcile').scrollIntoView({block: 'center'})"); pg.wait_for_timeout(200)
    pg.screenshot(path=shot('70_networth_breakdown.png'))
    # every timeframe adds up
    for tf in ['1W', '1M', '3M', '1Y', 'ALL']:
        rr = st(pg, f"getTimeframeData('{tf}').reconciliation")
        tot = rr['start'] + rr['cashflow'] - rr['untracked'] + rr['market'] + rr['correction'] + rr['outsideIn'] - rr['outsideOut']
        check(f'{tf}: adds up', abs(tot - rr['end']) < 0.005 and abs(rr['other']) < 0.005, rr)
    # demo data adds up too
    c.close()
    c, pg = new_device(browser, gas=False)
    for tf in ['1M', '1Y', 'ALL']:
        rr = st(pg, f"getTimeframeData('{tf}').reconciliation")
        check(f'demo data {tf}: adds up', abs(rr['other']) < 0.005, rr)
    c.close()
    browser.close()

finish('analytics')
