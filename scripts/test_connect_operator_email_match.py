#!/usr/bin/env python3
"""Offline checks for strict company I&C work-email matching. No network/mail."""
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from connect_operator_email_match import named_contacts_html,match_named_contacts,email_ok,persist_published_business_emails

def person(name,company,role,email):
    return '<script type="application/ld+json">'+json.dumps({
        "@type":"Person","name":name,"jobTitle":role,
        "worksFor":{"@type":"Organization","name":company},"email":email
    })+'</script>'

class TestOperatorEmail(unittest.TestCase):
    def setUp(self):
        self.people=[{"id":"p1","name":"Mary Example","company":"Example Operator","role":"Principal Metering Engineer"}]
    def matched(self,html):
        return match_named_contacts(named_contacts_html(html,"Example Operator"),self.people,"Example Operator")
    def test_explicit_technical_person(self):
        results=self.matched(person("Mary Example","Example Operator","Principal Metering Engineer","mary@example.org"))
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]["email"],"mary@example.org")
    def test_reject_wrong_company(self):
        self.assertEqual(self.matched(person("Mary Example","Other Company","Principal Metering Engineer","mary@example.org")),[])
    def test_reject_generic_inbox(self):
        self.assertEqual(self.matched(person("Mary Example","Example Operator","Senior Instrument Engineer","sales@example.org")),[])
    def test_reject_marketing(self):
        self.assertEqual(self.matched(person("Mary Example","Example Operator","Marketing Manager","mary@example.org")),[])
    def test_reject_unmatched_name(self):
        self.assertEqual(self.matched(person("Another Person","Example Operator","Principal Metering Engineer","another@example.org")),[])
    def test_staff_card(self):
        html='<article><p>Name: Mary Example</p><p>Role: Instrument Engineer</p><p>Company: Example Operator</p><p>Email: mary@example.org</p></article>'
        self.assertEqual(len(self.matched(html)),1)
    def test_reject_ambiguous_card(self):
        html='<article><p>Name: Mary Example</p><p>Role: Instrument Engineer</p><p>Company: Example Operator</p><p>Email: mary@example.org</p><p>Other email: another@example.org</p></article>'
        self.assertEqual(self.matched(html),[])
    def test_named_contact_without_repeated_role(self):
        html='<article><p>Name: Mary Example</p><p>Company: Example Operator</p><p>Email: mary@example.org</p></article>'
        results=self.matched(html)
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]["professional_id"],"p1")
    def test_reject_personal_mailbox(self):
        self.assertFalse(email_ok("mary@gmail.com"))
        self.assertFalse(email_ok("mary@outlook.com"))
    def test_public_github_saved_business_contact(self):
        import tempfile
        from unittest.mock import patch
        import connect_operator_email_match as matcher
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"contacts.json"
            target.write_text('{"contacts":[]}',encoding="utf-8")
            item={"professional_id":"p1","name":"Mary Example","company":"Example Operator",
                  "email":"mary@example.org","role":"Principal Metering Engineer",
                  "evidence_type":"staff_card","source_url":"https://example.org/engineering"}
            with patch.object(matcher,"PUBLIC",target):
                created,total=persist_published_business_emails([item],self.people)
                self.assertEqual((created,total),(1,1))
                created2,total2=persist_published_business_emails([item],self.people)
                self.assertEqual((created2,total2),(0,1))
                saved=json.loads(target.read_text())
                self.assertEqual(saved["contacts"][0]["email"],"mary@example.org")
                self.assertFalse(saved["contacts"][0]["contact_eligible"])
    def test_reject_masked_email(self):
        html=person("Mary Example","Example Operator","Instrument Engineer","m***@example.org")
        self.assertEqual(self.matched(html),[])

if __name__=="__main__":
    unittest.main()
