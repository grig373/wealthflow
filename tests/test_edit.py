"""WealthFlow browser tests: edit."""
import json, math, datetime
from harness import *

with sync_playwright() as p:
    b = launch_browser(p)
    c = new_context(b, viewport={'width': 412, 'height': 915}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = c.new_page(); setup(page)
    page.goto(BASE); page.wait_for_timeout(700)

    # demo data: edit a preloaded entry from the Ledger
    page.evaluate("switchView('transactions')"); page.wait_for_timeout(100)
    page.fill('#txSearchInput', 'Trattoria'); page.wait_for_timeout(100)
    tid = st(page, "document.querySelector('#transactionsList .tx-row').dataset.txid")
    rev0 = bal(page, 'Revolut')
    page.click('#transactionsList .tx-row')
    check('row tap opens Edit Entry', page.is_visible('#txModal') and page.inner_text('#txModalTitle') == 'Edit Entry')
    check('prefilled amount/note/category', page.input_value('#txAmount') == '42.50' and page.input_value('#txNote') == 'Trattoria dinner' and st(page, "state.selectedCategory") == 'Dining')
    check('prefilled account', page.input_value('#txAccount') == acc_id(page, 'Revolut'))
    check('edit shows balance toggle + delete', page.is_visible('#txEditBalanceGroup') and page.is_visible('#txDeleteBtn'))
    page.screenshot(path=shot('11_edit_entry.png'))
    page.fill('#txAmount', '50')
    page.click('#txCategoryPills button:has-text("Entertainment")')
    page.click('#txSubmitBtn'); page.wait_for_timeout(150)
    t = st(page, f"state.transactions.find(t => t.id === '{tid}')")
    check('edit saved in place (same id)', t and t['amount'] == 50 and t['category'] == 'Entertainment' and st(page, "state.transactions.filter(t=>t.id==='%s').length" % tid) == 1)
    check('balance adjusted by difference', abs(bal(page, 'Revolut') - (rev0 - 7.5)) < 1e-9, (rev0, bal(page, 'Revolut')))

    # move it to UniCredit and change to income
    uni0, rev1 = bal(page, 'UniCredit'), bal(page, 'Revolut')
    page.click('#transactionsList .tx-row')
    page.click('button[data-txtype="income"]')
    page.select_option('#txAccount', acc_id(page, 'UniCredit'))
    page.click('#txSubmitBtn'); page.wait_for_timeout(150)
    check('type+account change: old reverted, new applied', abs(bal(page, 'Revolut') - (rev1 + 50)) < 1e-9 and abs(bal(page, 'UniCredit') - (uni0 + 50)) < 1e-9)
    check('category reset to an income category', st(page, f"state.transactions.find(t => t.id === '{tid}').category") in ('Salary',))

    # toggle off balance update
    page.fill('#txSearchInput', 'Trattoria'); page.wait_for_timeout(80)
    uni1 = bal(page, 'UniCredit')
    page.click('#transactionsList .tx-row')
    page.fill('#txAmount', '999')
    page.uncheck('#txEditAdjustBalance')
    page.click('#txSubmitBtn'); page.wait_for_timeout(150)
    check('balance untouched when toggle off', abs(bal(page, 'UniCredit') - uni1) < 1e-9 and st(page, f"state.transactions.find(t => t.id === '{tid}').amount") == 999)

    # transfers
    page.fill('#txSearchInput', 'ETF PAC'); page.wait_for_timeout(80)
    trid = st(page, "document.querySelector('#transactionsList .tx-row').dataset.txid")
    etf0, rev2, uni2 = bal(page, 'VWCE Portfolio'), bal(page, 'Revolut'), bal(page, 'UniCredit')
    page.click('#transactionsList .tx-row')
    check('transfer prefilled', page.is_visible('#txFromAccount') and page.input_value('#txFromAccount') == acc_id(page, 'UniCredit') and page.input_value('#txToAccount') == acc_id(page, 'VWCE Portfolio'))
    page.select_option('#txFromAccount', acc_id(page, 'Revolut'))
    page.click('#txSubmitBtn'); page.wait_for_timeout(150)
    check('transfer source changed', abs(bal(page, 'UniCredit') - (uni2 + 500)) < 1e-9 and abs(bal(page, 'Revolut') - (rev2 - 500)) < 1e-9 and abs(bal(page, 'VWCE Portfolio') - etf0) < 1e-9)

    # category that no longer exists stays selected
    page.fill('#txSearchInput', 'Esselunga'); page.wait_for_timeout(80)
    eid = st(page, "document.querySelector('#transactionsList .tx-row').dataset.txid")
    print('  esselunga rows:', st(page, "document.querySelectorAll('#transactionsList .tx-row').length"))
    page.evaluate(f"state.transactions.find(t => t.id === '{eid}').category = 'Supermercato'; renderAll();")
    page.click('#transactionsList .tx-row')
    check('unknown category kept as a pill', page.is_visible('#txCategoryPills button:has-text("Supermercato")') and st(page, "state.selectedCategory") == 'Supermercato')
    page.click('#txSubmitBtn'); page.wait_for_timeout(120)
    check('unknown category preserved on save', st(page, f"state.transactions.find(t => t.id === '{eid}').category") == 'Supermercato')

    # row delete button does not open edit; delete from inside edit
    n0 = st(page, "state.transactions.length")
    page.click('#transactionsList [aria-label="Delete transaction"]'); page.wait_for_timeout(120)
    check('row X deletes (with Undo), does not open edit', st(page, "state.transactions.length") == n0 - 1 and not page.is_visible('#txModal') and page.is_visible('#toastAction'))
    page.click('#toastAction'); page.wait_for_timeout(120)
    check('undo brings it back', st(page, "state.transactions.length") == n0)
    page.click('#transactionsList .tx-row')
    page.click('#txDeleteBtn'); page.wait_for_timeout(150)
    check('delete from edit closes sheet and removes', st(page, "state.transactions.length") == n0 - 1 and not page.is_visible('#txModal'))

    # new entry afterwards is a fresh form
    page.evaluate("openTransactionModal('expense')")
    check('new entry resets edit mode', page.inner_text('#txModalTitle') == 'New Entry' and page.input_value('#txAmount') == '' and not page.is_visible('#txDeleteBtn'))
    page.keyboard.press('Escape')

    # recent activity rows editable too
    page.evaluate("switchView('overview')"); page.wait_for_timeout(150)
    page.click('#overviewRecentList .tx-row')
    check('recent activity row opens edit', page.inner_text('#txModalTitle') == 'Edit Entry')
    page.keyboard.press('Escape')

    # entry whose account was deleted
    page.evaluate("state.accounts = state.accounts.filter(a => a.name !== 'VWCE Portfolio'); renderAll();")
    page.evaluate("switchView('transactions')"); page.fill('#txSearchInput', 'ETF'); page.wait_for_timeout(80)
    page.click('#transactionsList .tx-row'); page.wait_for_timeout(100)
    check('deleted-account entry opens with hint', page.is_visible('#txModal') and 'deleted' in page.inner_text('#toast'))
    page.keyboard.press('Escape')
    c.close(); b.close()

finish('edit')
