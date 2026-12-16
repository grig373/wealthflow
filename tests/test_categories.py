"""WealthFlow browser tests: editing categories (rename, icon, colour, merge, delete) and syncing those edits."""
from harness import *

def cat(pg, type_, name):
    return st(pg, f"state.categories.{type_}.find(c => c.name === {json.dumps(name)}) || null")

def count(pg, type_, name):
    return st(pg, f"state.transactions.filter(t => t.type === '{type_}' && t.category === {json.dumps(name)}).length")

def open_categories(pg, tab='expense'):
    pg.evaluate(f"openCategoryModal('{tab}')"); pg.wait_for_timeout(150)

with sync_playwright() as p:
    browser = launch_browser(p)

    # ---------- local device with demo data made "real" ----------
    c, pg = new_device(browser, gas=False)
    pg.evaluate("state.isSampleData = false; saveDatabaseToStorage({markSample:false}); renderAll();")
    groceries_n = count(pg, 'expense', 'Groceries')
    open_categories(pg)
    row = pg.inner_text('#categoryManageList')
    check('list shows entry counts and budget', f'{groceries_n} entries' in row and 'budget €250' in row, row[:200])

    # ---------- rename + icon + colour ----------
    pg.click('#categoryManageList button[aria-label="Edit Groceries"]')
    check('tap opens edit mode, prefilled', pg.input_value('#newCatName') == 'Groceries' and pg.inner_text('#catFormSubmit') == 'Save Changes' and pg.is_visible('#catFormCancel'))
    check('hint explains entries + budget follow', f'its {groceries_n} entries and its budget' in pg.inner_text('#catFormHint'))
    pg.screenshot(path=shot('60_category_edit.png'))
    pg.fill('#newCatName', 'Supermarket')
    pg.click("#catIconPicker button[onclick=\"selectNewCatIcon('coffee')\"]")
    pg.click("#catColorPicker button[onclick=\"selectNewCatColor('#8B5CF6')\"]")
    pg.click('#catFormSubmit'); pg.wait_for_timeout(200)
    new = cat(pg, 'expense', 'Supermarket')
    check('renamed with new icon + colour', new and new['icon'] == 'coffee' and new['color'] == '#8B5CF6' and cat(pg, 'expense', 'Groceries') is None)
    check('all entries moved to the new name', count(pg, 'expense', 'Supermarket') == groceries_n and count(pg, 'expense', 'Groceries') == 0)
    check('moved entries marked as changed (for sync)', st(pg, "state.transactions.filter(t => t.category === 'Supermarket').every(t => t.updatedAt)"))
    check('budget follows the rename', st(pg, "state.budgets.Supermarket === 250 && !('Groceries' in state.budgets)"))
    check('old name recorded as removed (for other devices)', st(pg, "Boolean(state.deleted.cat['expense:groceries'])"))
    check('toast reports entries updated', f'{groceries_n} entries updated' in pg.inner_text('#toast'))
    check('form back to add mode', pg.inner_text('#catFormSubmit') == 'Create Category' and pg.input_value('#newCatName') == '')
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('budgets card shows new name', 'Supermarket' in pg.inner_text('#budgetsBody'))
    pg.evaluate("switchView('transactions')"); pg.wait_for_timeout(150)
    check('ledger shows the new name', 'Supermarket' in pg.inner_text('#transactionsList') and 'Groceries' not in pg.inner_text('#transactionsList'))
    check('ledger category filter updated', 'Supermarket' in pg.inner_text('#txFilterCategory') and 'Groceries' not in pg.inner_text('#txFilterCategory'))

    # ---------- case-only rename ----------
    open_categories(pg)
    pg.click('#categoryManageList button[aria-label="Edit Supermarket"]')
    pg.fill('#newCatName', 'SuperMarket'); pg.click('#catFormSubmit'); pg.wait_for_timeout(150)
    check('case-only rename works, nothing tombstoned', cat(pg, 'expense', 'SuperMarket') and count(pg, 'expense', 'SuperMarket') == groceries_n and not st(pg, "Boolean(state.deleted.cat['expense:supermarket'])"))

    # ---------- cancel ----------
    pg.click('#categoryManageList button[aria-label="Edit Transport"]')
    pg.fill('#newCatName', 'Mobility'); pg.click('#catFormCancel'); pg.wait_for_timeout(100)
    check('cancel leaves it unchanged', cat(pg, 'expense', 'Transport') and not cat(pg, 'expense', 'Mobility') and pg.inner_text('#catFormSubmit') == 'Create Category')

    # ---------- merge ----------
    dining_n = count(pg, 'expense', 'Dining')
    ent_n = count(pg, 'expense', 'Entertainment')
    pg.click('#categoryManageList button[aria-label="Edit Dining"]')
    pg.fill('#newCatName', 'entertainment'); pg.click('#catFormSubmit'); pg.wait_for_timeout(150)
    check('existing name asks to merge', pg.is_visible('#confirmModal') and 'Merge into "Entertainment"' in pg.inner_text('#confirmTitle'))
    confirm(pg)
    check('merge moves entries and removes the old one', not cat(pg, 'expense', 'Dining') and count(pg, 'expense', 'Entertainment') == dining_n + ent_n and count(pg, 'expense', 'Dining') == 0)
    check('merge keeps the target budget', st(pg, "!('Dining' in state.budgets)"))

    # ---------- delete with entries -> Other ----------
    shop_n = count(pg, 'expense', 'Shopping')
    other_n = count(pg, 'expense', 'Other')
    pg.click('#categoryManageList button[aria-label="Edit Shopping"] + button')
    check('delete with entries asks first', pg.is_visible('#confirmModal') and 'move to "Other"' in pg.inner_text('#confirmMessage'))
    confirm(pg)
    check('deleted category entries moved to Other', not cat(pg, 'expense', 'Shopping') and count(pg, 'expense', 'Other') == shop_n + other_n)
    check('deleted category budget removed', st(pg, "!('Shopping' in state.budgets) && !('Other' in state.budgets)"))
    # delete without entries -> immediate
    pg.click('#categoryManageList button[aria-label="Edit Travel"] + button'); pg.wait_for_timeout(150)
    check('empty category deletes straight away', not cat(pg, 'expense', 'Travel') and not pg.is_visible('#confirmModal'))

    # ---------- income tab ----------
    pg.click('#catTabIncome'); pg.wait_for_timeout(100)
    sal_n = count(pg, 'income', 'Salary')
    pg.click('#categoryManageList button[aria-label="Edit Salary"]')
    check('income icons include salary/interest', st(pg, "document.querySelectorAll('#catIconPicker button').length") >= 20)
    pg.fill('#newCatName', 'Stipendio'); pg.click('#catFormSubmit'); pg.wait_for_timeout(150)
    check('income rename moves income entries only', count(pg, 'income', 'Stipendio') == sal_n and cat(pg, 'income', 'Stipendio') and count(pg, 'expense', 'Stipendio') == 0)
    pg.screenshot(path=shot('61_categories_income.png'))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(150)

    # ---------- edited categories in the entry form ----------
    pg.evaluate("openTransactionModal('expense')")
    pills = pg.inner_text('#txCategoryPills')
    check('entry form shows edited categories', 'SuperMarket' in pills and 'Groceries' not in pills and 'Dining' not in pills)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
    pg.reload(); pg.wait_for_timeout(700)
    check('edits survive reload', cat(pg, 'expense', 'SuperMarket') and cat(pg, 'income', 'Stipendio') and not cat(pg, 'expense', 'Groceries'))
    c.close()

    # ---------- syncs to another device ----------
    A, pa = new_device(browser)
    pa.click('#demoBanner button'); confirm(pa); settle(pa, 400)
    add_account(pa, 'Revolut', 1000); settle(pa)
    add_expense(pa, 10, 'Revolut', 'Esselunga', cat='Groceries'); settle(pa)
    B, pb = new_device(browser)
    check('B has Groceries entry', count(pb, 'expense', 'Groceries') == 1)
    open_categories(pa)
    pa.click('#categoryManageList button[aria-label="Edit Groceries"]')
    pa.fill('#newCatName', 'Spesa'); pa.click('#catFormSubmit'); settle(pa)
    pb.evaluate("lastPullAt = 0; maybePullFromCloud()"); settle(pb, 900)
    check('rename reaches the other device', cat(pb, 'expense', 'Spesa') and not cat(pb, 'expense', 'Groceries') and count(pb, 'expense', 'Spesa') == 1)
    A.close(); B.close()

    # ---------- auto-interest follows a renamed Interest category ----------
    c, pg = new_device(browser, gas=False)
    pg.evaluate("""() => {
      state.isSampleData = false;
      const d = new Date(); d.setDate(d.getDate() - 3);
      const start = d.toISOString().slice(0, 10);
      state.accounts.push({ id: 'acc_int_test', name: 'Revolut', type: 'bank', balance: 1000, openingBalance: 1000, updatedAt: nowISO(),
        interest: { enabled: true, tiers: [{ upTo: 6000, rate: 2.5 }, { upTo: null, rate: 1.25 }], startDate: start, lastAccruedDate: '' } });
      saveDatabaseToStorage({}); runDailyAutomations();
    }""")
    check('interest credited under Interest', st(pg, "state.transactions.some(t => t.auto === 'interest' && t.category === 'Interest')"))
    open_categories(pg, 'income')
    pg.click('#categoryManageList button[aria-label="Edit Interest"]')
    pg.fill('#newCatName', 'Interessi'); pg.click('#catFormSubmit'); pg.wait_for_timeout(150)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    pg.evaluate("""() => { const a = state.accounts.find(x => x.id === 'acc_int_test'); const d = new Date(); d.setDate(d.getDate() - 2);
      a.interest.lastAccruedDate = d.toISOString().slice(0, 10); state.transactions = state.transactions.filter(t => t.auto !== 'interest' || t.category === 'Interessi');
      runDailyAutomations(); }""")
    check('new interest uses the renamed category, Interest not recreated', st(pg, "state.transactions.filter(t => t.auto === 'interest').every(t => t.category === 'Interessi') && !state.categories.income.some(c => c.name === 'Interest')"))
    c.close()
    browser.close()

finish('category')
