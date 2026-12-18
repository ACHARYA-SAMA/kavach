"""Support sees only the customers assigned to them: directly, or through a case that is still open. A Teller and a
branch Manager see only customers whose home branch is their own (the branch column of the staff file).

Every bank table a query reads is swapped for the same table cut down to those customers, before anything is joined,
filtered, counted or added up, so no shape of query can reach past them. How a table ties to a customer comes from
the catalog: its customer key, else its account number through the accounts table. A table that can't be tied to a
customer and holds anything tagged is refused rather than shown whole."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import sqlglot
from sqlglot import exp

from .lineage import SQLGLOT_DIALECT, QueryRejected

ROLES = {"Support"}
BRANCH_ROLES = {"Teller", "Manager"}
PEOPLE, PERSON, HOME_BRANCH = "customers", "customer_id", "home_branch"
CASES, CASE_ID, CASE_CUSTOMER, CASE_STATUS = "support_tickets", "ticket_id", "customer_id", "status"
OPEN = ("OPEN", "IN PROGRESS")


def _never() -> exp.Expression:
    return exp.EQ(this=exp.Literal.number(1), expression=exp.Literal.number(0))


class Scope:
    def __init__(self, dialect: str, catalog: dict, keys_of: Callable[[str], list[str]],
                 customers: list[str], tickets: list[str], branch: str = ""):
        self.dialect = SQLGLOT_DIALECT[dialect]
        self.customers, self.tickets = sorted(set(customers)), sorted(set(tickets))
        self.branch = branch
        tables: dict[str, list[dict[str, Any]]] = {}
        for e in catalog.values():
            tables.setdefault(e["table"], []).append(e)

        def col(t: str, detector: str) -> str | None:
            return next((e["column"] for e in tables[t] if e["detector"] == detector), None)

        # the accounts table: its own key is an account number, and it says whose account it is
        self.home = next(((t, a, c) for t in tables if (c := col(t, "CUSTOMER_ID")) and (a := col(t, "ACCOUNT_NUMBER"))
                          and a.lower() in {k.lower() for k in keys_of(t)}), None)
        self.rules: dict[str, tuple[str, str | None]] = {}
        for t, entries in tables.items():
            if c := col(t, "CUSTOMER_ID"):
                self.rules[t.lower()] = ("customer", c)
            elif (a := col(t, "ACCOUNT_NUMBER")) and self.home:
                self.rules[t.lower()] = ("account", a)
            elif all(not e["tag"] and e["status"] != "REVIEW" for e in entries):
                self.rules[t.lower()] = ("open", None)      # reference data such as branches: nobody's record

    def _members(self, column: str) -> exp.Expression:
        c = exp.column(column, quoted=True)
        parts = []
        if self.customers:
            parts.append(c.isin(*(exp.Literal.string(x) for x in self.customers)))
        if self.tickets:
            cases = exp.select(exp.column(CASE_CUSTOMER, quoted=True)).from_(exp.to_table(CASES)).where(exp.and_(
                exp.column(CASE_ID, quoted=True).isin(*(exp.Literal.string(x) for x in self.tickets)),
                exp.column(CASE_STATUS, quoted=True).isin(*(exp.Literal.string(x) for x in OPEN))))
            parts.append(c.isin(query=cases))
        if self.branch:
            parts.append(c.isin(query=exp.select(exp.column(PERSON, quoted=True)).from_(exp.to_table(PEOPLE)).where(
                exp.column(HOME_BRANCH, quoted=True).eq(exp.Literal.string(self.branch)))))
        return exp.or_(*parts) if parts else _never()

    def _where(self, kind: str, column: str) -> exp.Expression:
        if kind == "customer":
            return self._members(column)
        table, acct, cust = self.home
        own = exp.select(exp.column(acct, quoted=True)).from_(exp.to_table(table)).where(self._members(cust))
        return exp.column(column, quoted=True).isin(query=own)

    def restrict(self, sql: str) -> str:
        """The same query, reading only rows of assigned customers from every bank table it names."""
        tree = sqlglot.parse_one(sql, read=self.dialect)
        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        for t in list(tree.find_all(exp.Table)):
            if t.name.lower() in ctes:
                continue
            rule = self.rules.get(t.name.lower())
            if rule is None:
                raise QueryRejected("OUT_OF_SCOPE", f"{t.name} can't be tied to a customer, so it can't be cut down to "
                                                    f"the customers assigned to you.")
            kind, column = rule
            if kind == "open":
                continue
            inner = t.copy()
            inner.set("alias", None)
            alias = t.args["alias"].copy() if t.args.get("alias") else exp.TableAlias(this=t.this.copy())
            t.replace(exp.Subquery(this=exp.select("*").from_(inner).where(self._where(kind, column)), alias=alias))
        return tree.sql(dialect=self.dialect, comments=False)

    def holds(self, run: Callable[[str], Any], table: str, key_column: str, key_value: str) -> int:
        """How many assigned rows of table have this key."""
        q = exp.select(exp.Count(this=exp.Star())).from_(exp.to_table(table)).where(
            exp.column(key_column, quoted=True).eq(exp.Literal.string(key_value)))
        return int(run(self.restrict(q.sql(dialect=self.dialect)))[1][0][0])
