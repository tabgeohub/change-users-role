import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app as dashboard


class ExtensionMemberDetailsTests(unittest.TestCase):
    def setUp(self):
        dashboard._people_cache.clear()
        self.context = dashboard.app.test_request_context()
        self.context.push()
        self.gis = SimpleNamespace(users=SimpleNamespace(get=Mock()))
        self.inventory = patch.object(dashboard, 'license_inventory', return_value=(
            [{'id': 'creatorUT', 'name': 'Organization Creator'}],
            [{'id': 'custom-role', 'name': 'GIS Analyst'}],
        ))
        self.inventory.start()

    def tearDown(self):
        self.inventory.stop()
        self.context.pop()
        dashboard._people_cache.clear()

    def profile(self):
        return {'username': 'alex', 'fullName': 'Alex',
                'userLicenseTypeId': 'creatorUT', 'roleId': 'custom-role', 'role': 'org_user'}

    def test_sparse_search_results_are_hydrated_and_cached(self):
        self.gis.users.get.return_value = self.profile()
        with patch.object(dashboard, '_user_pages', return_value=([{'username': 'alex', 'userType': 'arcgisonly'}], False)):
            people = dashboard._cached_people(self.gis)
            self.assertEqual(people[0]['user_type'], 'Organization Creator')
            self.assertEqual(people[0]['role'], 'GIS Analyst')
            self.assertEqual(people[0]['role_id'], 'custom-role')
            self.assertEqual(dashboard._cached_people(self.gis), people)
            self.gis.users.get.assert_called_once_with('alex')

    def test_entitlement_holder_missing_from_search_is_resolved(self):
        self.gis.users.get.return_value = self.profile()
        with patch.object(dashboard, '_user_pages', return_value=([], False)):
            dashboard._cached_people(self.gis)
            people = dashboard._cached_people(self.gis, ['alex'])
        self.assertEqual(people[0]['full_name'], 'Alex')
        self.assertEqual(people[0]['user_type_id'], 'creatorUT')
        self.assertEqual(people[0]['role'], 'GIS Analyst')

    def test_complete_records_do_not_fetch_individual_profiles(self):
        with patch.object(dashboard, '_user_pages', return_value=([self.profile()], False)):
            people = dashboard._cached_people(self.gis, ['ALEX'])
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]['role'], 'GIS Analyst')
        self.gis.users.get.assert_not_called()

    def test_unavailable_profile_preserves_known_values(self):
        self.gis.users.get.side_effect = RuntimeError('Portal unavailable')
        with patch.object(dashboard, '_user_pages', return_value=([{'username': 'alex', 'role': 'org_user'}], False)):
            with self.assertLogs(dashboard.app.logger, level='WARNING'):
                people = dashboard._cached_people(self.gis)
        self.assertEqual(people[0]['role'], 'User')
        self.assertEqual(people[0]['user_type_id'], '')


if __name__ == '__main__':
    unittest.main()
