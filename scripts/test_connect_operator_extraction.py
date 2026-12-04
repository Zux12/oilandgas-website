#!/usr/bin/env python3
"""Deterministic tests for operator candidate extraction; no network or outreach."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from connect_operator_extraction import candidates_from_html, unstructured_candidates, normalized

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

    def test_plain_staff_card(self):
        h='<article><p>Name: Mary Example</p><p>Position: Principal Metering Engineer</p><p>Company: Example Operator</p><p>Email: mary@example.org</p></article>'
        matches=unstructured_candidates(h,"https://example.com/people","Example Operator",{normalized("Example Operator")})
        self.assertEqual(len(matches),1)
        self.assertEqual(matches[0]["name"],"Mary Example")
        self.assertEqual(matches[0]["role"],"Principal Metering Engineer")
        self.assertNotIn("email",matches[0])
        self.assertNotIn("mary@example.org",str(matches))
    def test_unstructured_reject_wrong_employer(self):
        h='<article><p>Name: Mary Example</p><p>Position: Principal Metering Engineer</p><p>Company: Other Operator</p></article>'
        self.assertEqual(unstructured_candidates(h,"https://example.com/people","Example Operator",{normalized("Example Operator")}),[])
    def test_unstructured_reject_disconnected_prose(self):
        h='<article><p>Our metering engineers work on control systems. Contact the company for more details.</p><p>Mary Example attended an event.</p></article>'
        self.assertEqual(unstructured_candidates(h,"https://example.com/people","Example Operator",{normalized("Example Operator")}),[])
    def test_unstructured_reject_marketing(self):
        h='<article><p>Name: Mary Example</p><p>Position: Marketing Manager</p><p>Company: Example Operator</p></article>'
        self.assertEqual(unstructured_candidates(h,"https://example.com/people","Example Operator",{normalized("Example Operator")}),[])
    def test_unstructured_role_row(self):
        h='<ul><li>Mary Example — Senior Instrumentation Engineer — Example Operator</li></ul>'
        matches=unstructured_candidates(h,"https://example.com/staff","Example Operator",{normalized("Example Operator")})
        self.assertEqual(len(matches),1)

if __name__=="__main__":
    unittest.main()
