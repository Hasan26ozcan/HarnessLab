import unittest

from account import Account, InsufficientFunds


class AccountTest(unittest.TestCase):
    def test_a_new_account_starts_at_zero(self):
        self.assertEqual(Account().balance, 0)
        self.assertEqual(Account()._balance, 0)

    def test_the_opening_balance_is_kept(self):
        self.assertEqual(Account(250).balance, 250)

    def test_a_negative_opening_balance_raises(self):
        with self.assertRaises(ValueError):
            Account(-1)

    def test_deposit_adds_and_returns_the_new_balance(self):
        account = Account(100)
        self.assertEqual(account.deposit(50), 150)
        self.assertEqual(account.balance, 150)

    def test_deposit_rejects_zero_and_negative_amounts(self):
        account = Account(100)
        for amount in (0, -5):
            with self.assertRaises(ValueError):
                account.deposit(amount)
        self.assertEqual(account.balance, 100)

    def test_withdraw_subtracts_and_returns_the_new_balance(self):
        account = Account(100)
        self.assertEqual(account.withdraw(30), 70)
        self.assertEqual(account.balance, 70)

    def test_withdrawing_the_entire_balance_is_allowed(self):
        account = Account(100)
        self.assertEqual(account.withdraw(100), 0)
        self.assertEqual(account.balance, 0)

    def test_withdrawing_too_much_raises_and_keeps_the_balance(self):
        account = Account(100)
        with self.assertRaises(InsufficientFunds):
            account.withdraw(101)
        self.assertEqual(account.balance, 100)

    def test_withdraw_rejects_zero_and_negative_amounts(self):
        account = Account(100)
        for amount in (0, -5):
            with self.assertRaises(ValueError):
                account.withdraw(amount)
        self.assertEqual(account.balance, 100)

    def test_transfer_moves_money_between_accounts(self):
        source, target = Account(100), Account(10)
        source.transfer(target, 40)
        self.assertEqual((source.balance, target.balance), (60, 50))

    def test_a_failed_transfer_changes_neither_account(self):
        source, target = Account(50), Account(10)
        with self.assertRaises(InsufficientFunds):
            source.transfer(target, 100)
        self.assertEqual((source.balance, target.balance), (50, 10))

    def test_transferring_to_the_same_account_raises(self):
        account = Account(100)
        with self.assertRaises(ValueError):
            account.transfer(account, 10)
        self.assertEqual(account.balance, 100)


if __name__ == "__main__":
    unittest.main()
