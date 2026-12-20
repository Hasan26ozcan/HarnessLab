import unittest

from account import Account, InsufficientFunds


class BasicFlowTest(unittest.TestCase):
    def test_new_account_is_empty(self):
        self.assertEqual(Account().balance, 0)

    def test_opening_balance(self):
        self.assertEqual(Account(250).balance, 250)

    def test_deposit(self):
        account = Account(100)
        account.deposit(50)
        self.assertEqual(account.balance, 150)

    def test_withdraw(self):
        account = Account(100)
        account.withdraw(30)
        self.assertEqual(account.balance, 70)

    def test_overdraft_raises(self):
        with self.assertRaises(InsufficientFunds):
            Account(10).withdraw(50)

    def test_transfer(self):
        source, target = Account(100), Account(0)
        source.transfer(target, 25)
        self.assertEqual(target.balance, 25)
