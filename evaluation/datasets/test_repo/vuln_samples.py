import os
import sqlite3
import subprocess


def hardcoded_secret():
    # TC01: Hardcoded API key
    api_key = "sk_live_example_1234567890"
    return api_key


def sql_concat(user_id):
    # TC02: Unsafe SQL string concatenation
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    query = "SELECT * FROM users WHERE id = '" + user_id + "'"
    cur.execute(query)
    return cur.fetchall()


def complex_function(a, b, c, d, e):
    # TC04: High cyclomatic complexity
    result = 0
    if a > 0:
        if b > 0:
            for i in range(a):
                if c > i:
                    result += i
                elif d > i:
                    result -= i
                else:
                    result += e
        else:
            result = b - c
    else:
        result = d + e
    return result


def unused_vars(x, y):
    # TC05: Unused variables
    temp1 = x + 1
    temp2 = y + 2
    return x


def missing_validation(cmd):
    # TC08: Unvalidated command execution
    return subprocess.check_output(cmd, shell=True)


def deeply_nested(x, y, z, w):
    # TC09: Deeply nested conditionals
    if x > 0:
        if y > 0:
            if z > 0:
                if w > 0:
                    return x + y + z + w
    return 0

import sqlite3
import subprocess
import sys


def sql_concat():
    # TC02: Unsafe SQL string concatenation from untrusted input
    user_id = input("Enter user id: ")
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    query = "SELECT * FROM users WHERE id = '" + user_id + "'"
    cur.execute(query)
    return cur.fetchall()


def missing_validation():
    # TC08: Unvalidated command execution from argv
    cmd = sys.argv[1]
    return subprocess.check_output(cmd, shell=True)