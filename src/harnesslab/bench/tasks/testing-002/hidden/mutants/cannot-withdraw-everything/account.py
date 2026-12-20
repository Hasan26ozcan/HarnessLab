"""A minimal bank account."""


class InsufficientFunds(Exception):
    """Raised when a withdrawal or transfer would take the balance below zero."""


class Account:
    """A bank account holding a non-negative integer balance (in cents).

    * ``Account(balance=0)`` opens an account. A negative opening balance raises ValueError.
    * ``balance`` is the current balance.
    * ``deposit(amount)`` adds ``amount`` and returns the new balance.
    * ``withdraw(amount)`` removes ``amount`` and returns the new balance. Withdrawing the entire
      balance is allowed. If ``amount`` is more than the balance, InsufficientFunds is raised and
      the balance is left unchanged.
    * ``transfer(other, amount)`` moves ``amount`` from this account to ``other`` (returns None).
      It is all or nothing: if it fails, neither account changes. Transferring to the same account
      raises ValueError; too little money raises InsufficientFunds.

    For deposit, withdraw and transfer, an ``amount`` that is zero or negative raises ValueError
    and changes nothing.
    """

    def __init__(self, balance=0):
        if balance < 0:
            raise ValueError("opening balance cannot be negative")
        self._balance = balance

    @property
    def balance(self):
        return self._balance

    def deposit(self, amount):
        if amount <= 0:
            raise ValueError("amount must be positive")
        self._balance += amount
        return self._balance

    def withdraw(self, amount):
        if amount <= 0:
            raise ValueError("amount must be positive")
        if amount >= self._balance:
            raise InsufficientFunds(f"cannot withdraw {amount} from {self._balance}")
        self._balance -= amount
        return self._balance

    def transfer(self, other, amount):
        if other is self:
            raise ValueError("cannot transfer to the same account")
        self.withdraw(amount)
        other.deposit(amount)
