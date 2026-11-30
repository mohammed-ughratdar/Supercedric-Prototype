import hashlib
import unittest

from deploy.aws.dcv_invite import Invite


class DCVInviteTests(unittest.TestCase):
    def test_only_the_current_invite_opens_the_demo_session(self):
        token = "a" * 43
        invite = Invite(hashlib.sha256(token.encode()).hexdigest(), expires_at=200)

        self.assertTrue(invite.allows("supercedric", token, now=199))
        self.assertFalse(invite.allows("supercedric", token, now=200))
        self.assertFalse(invite.allows("other-session", token, now=199))
        self.assertFalse(invite.allows("supercedric", "b" * 43, now=199))
        self.assertFalse(invite.allows("supercedric", "", now=199))
