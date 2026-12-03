import unittest

from examples.operator.passwords import hash_password, verify_password


class LocalPasswordsTests(unittest.TestCase):
    def test_password_verifiers_are_salted_and_check_the_password(self):
        first = hash_password('local fixture password')
        second = hash_password('local fixture password')
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password('local fixture password', first))
        self.assertFalse(verify_password('wrong password', first))
        self.assertFalse(verify_password('local fixture password', 'a' * 64))
        self.assertFalse(verify_password('local fixture password', first[:-1]))
