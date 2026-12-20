"""A minimal bank account."""


class InsufficientFunds(Exception):
    """Raised when a withdrawal or transfer would take the balance below zero."""


class Account:
    """A bank account that records every change as a ledger entry."""

    def __init__(self, balance=0):
        if balance < 0:
            raise ValueError("opening balance cannot be negative")
        self._entries = [balance]

    @property
    def balance(self):
        return sum(self._entries)

    def deposit(self, amount):
        if amount <= 0:
            raise ValueError("amount must be positive")
        self._entries.append(amount)
        return self.balance

    def withdraw(self, amount):
        if amount <= 0:
            raise ValueError("amount must be positive")
        if amount > self.balance:
            raise InsufficientFunds("not enough money")
        self._entries.append(-amount)
        return self.balance

    def transfer(self, other, amount):
        if other is self:
            raise ValueError("cannot transfer to the same account")
        self.withdraw(amount)
        other.deposit(amount)
