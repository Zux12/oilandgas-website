#!/usr/bin/env python3
"""Deterministic tests for operator candidate extraction; no network or outreach."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from connect_operator_extraction import candidates_from_html, normalized

def fixture(name, company, job, mail):
    import json
    return '<html><head><script type="application/ld+json">'+json.dumps({
        "@context":"https://schema.org", "@type":"Person",
        "name":name, "jobTitle":job, "worksFor":{"@type":"Organization","name":company},
        "email":mail
    })+'</script></head><body>Contact our team</body></html>'

class TestOperatorExtraction(unittest.TestCase):
    def test_positive_explicit_identity_and_role(self):
        html=fixture("Example Technical Engineer","Example Operator",
          "Principal Metering Engineer","sample@example.org")
        result=candidates_from_html(html,"https://example.com/team","Example Operator",{normalized("Example Operator")})
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["name"],"Example Technical Engineer")
        self.assertNotIn("email",result[0])
        self.assertNotIn("sample@example.org",repr(result))
        self.assertFalse(result[0]["contact_eligible"])
    def test_reject_different_employer(self):
        html=fixture("Example Technical Engineer","Unrelated Supplier",
          "Principal Metering Engineer","sample@example.org")
        self.assertEqual(candidates_from_html(html,"https://example.com/team",
          "Example Operator",{normalized("Example Operator")}),[])
    def test_reject_generic_role(self):
        html=fixture("Example Technical Engineer","Example Operator",
          "Marketing Executive","sample@example.org")
        self.assertEqual(candidates_from_html(html,"https://example.com/team",
          "Example Operator",{normalized("Example Operator")}),[])
    def test_reject_missing_employer(self):
        html='<script type="application/ld+json">{"@type":"Person","name":"Example Technical Engineer","jobTitle":"Principal Metering Engineer"}</script>'
        self.assertEqual(candidates_from_html(html,"https://example.com/team",
          "Example Operator",{normalized("Example Operator")}),[])

if __name__=="__main__":
    unittest.main()
