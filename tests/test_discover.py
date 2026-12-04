from unittest import TestCase
from discover import discover


class DiscoveryTest(TestCase):
    def test_method_with_extra_annotation(self):
        source = """package demo;
class Example {
    @Test
    @SuppressWarnings("unchecked")
    void keepsNumber() {}
    void helper() {}
    @Test public void keepsField() {}
}"""
        self.assertEqual(discover(source, "Example")["methods"], ["keepsNumber", "keepsField"])

    def test_skip_unsupported_signature(self):
        source = "package demo;\nclass Example {\n@Test void check(int x) {}\n}"
        with self.assertRaises(ValueError):
            discover(source, "Example")
