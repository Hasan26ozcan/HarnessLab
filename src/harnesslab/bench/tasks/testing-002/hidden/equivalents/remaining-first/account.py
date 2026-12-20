"""A minimal bank account."""


class InsufficientFunds(Exception):
    """Raised when a withdrawal or transfer would take the balance below zero."""


class Account:
    """A bank account that works out the remaining balance before changing anything."""

    def __init__(self, balance=0):
        if not balance >= 0:
            raise ValueError("opening balance cannot be negative")
        self._cents = balance

    @property
    def balance(self):
        return self._cents

    def deposit(self, amount):
        if not amount > 0:
            raise ValueError("amount must be positive")
        self._cents = self._cents + amount
        return self._cents

    def withdraw(self, amount):
        if not amount > 0:
            raise ValueError("amount must be positive")
        remaining = self._cents - amount
        if remaining < 0:
            raise InsufficientFunds("not enough money")
        self._cents = remaining
        return remaining

    def transfer(self, other, amount):
        if self is other:
            raise ValueError("cannot transfer to the same account")
        if not amount > 0:
            raise ValueError("amount must be positive")
        if amount > self._cents:
            raise InsufficientFunds("not enough money")
        self._cents -= amount
        other.deposit(amount)
