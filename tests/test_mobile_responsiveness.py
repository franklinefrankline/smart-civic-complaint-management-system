import os
import unittest

from app import create_app, db
from app.models.department import Department
from app.models.user import User


class MobileResponsivenessTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app('testing')
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.client = self.app.test_client()
        db.create_all()

        self.dept = Department(name='Water Supply', code='WTR-MOB', is_active=True)
        db.session.add(self.dept)
        db.session.flush()

        self.admin = User(role='admin', full_name='Mobile Admin', email='admin.mob@test.gov', mobile_number='9888000001', is_active=True)
        self.admin.set_password('Admin@123')
        self.officer = User(role='officer', department_id=self.dept.id, full_name='Mobile Officer', email='officer.mob@test.gov', mobile_number='9888000002', is_active=True)
        self.officer.set_password('Officer@123')
        self.worker = User(role='worker', department_id=self.dept.id, full_name='Mobile Worker', email='worker.mob@test.gov', mobile_number='9888000003', is_active=True)
        self.worker.set_password('Worker@123')
        self.citizen = User(role='citizen', full_name='Mobile Citizen', email='citizen.mob@test.gov', mobile_number='9888000004', is_active=True)
        self.citizen.set_password('Citizen@123')

        db.session.add_all([self.admin, self.officer, self.worker, self.citizen])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_css_breakpoints_scroll_and_mobile_table_rules(self):
        css_path = os.path.join(self.app.root_path, 'static', 'css', 'main.css')
        css = open(css_path, 'r', encoding='utf-8').read()

        # Root horizontal overflow protection without breaking sticky headers
        self.assertIn('overflow-x: clip;', css)
        self.assertIn('body.scf-scroll-locked {', css)

        # Required responsive breakpoints
        self.assertIn('@media (max-width: 1023px)', css)
        self.assertIn('@media (max-width: 900px)', css)
        self.assertIn('@media (max-width: 767px)', css)
        self.assertIn('@media (max-width: 374px)', css)
        self.assertIn('@media (min-width: 480px) and (max-width: 767px)', css)

        # Mobile dashboard sticky header & drawer collapse reset
        self.assertIn('.mobile-dashboard-header {', css)
        self.assertIn('overflow-y: visible !important;', css)
        self.assertIn('table.table.mobile-cards-table', css)
        self.assertIn('.modal-dialog', css)
        self.assertIn('max-height: calc(100dvh - 1.3rem) !important;', css)

    def test_js_scroll_lock_mobile_nav_and_table_enhancer(self):
        js_path = os.path.join(self.app.root_path, 'static', 'js', 'main.js')
        js = open(js_path, 'r', encoding='utf-8').read()

        self.assertIn('window.syncScrollLock', js)
        self.assertIn('window.enhanceResponsiveTables', js)
        self.assertIn('mobile-cards-table', js)
        self.assertIn('window.toggleMobileSidebar(false)', js)

    def test_public_and_all_role_pages_render_viewport_and_mobile_controls(self):
        for url in ['/', '/about', '/how-it-works', '/departments', '/track', '/contact', '/auth/login', '/auth/register']:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200, msg=f'Public page failed: {url}')
            html = res.get_data(as_text=True)
            self.assertIn('name="viewport" content="width=device-width, initial-scale=1.0', html)
            self.assertIn('id="mobileNavToggle"', html)
            self.assertIn('class="mobile-nav-menu-item"', html)

        home_html = self.client.get('/').get_data(as_text=True)
        self.assertIn('class="container hero-grid"', home_html)
        self.assertIn('class="stagger-in workflow-grid"', home_html)
        self.assertIn('class="stagger-in dept-showcase-grid"', home_html)

        role_checks = [
            ('admin.mob@test.gov', 'Admin@123', ['/admin/dashboard', '/admin/complaints', '/admin/users', '/admin/analytics', '/admin/settings']),
            ('officer.mob@test.gov', 'Officer@123', ['/officer/dashboard', '/officer/complaints', '/officer/workers', '/officer/assignments', '/officer/verification']),
            ('worker.mob@test.gov', 'Worker@123', ['/worker/dashboard', '/worker/tasks', '/worker/history', '/worker/profile']),
            ('citizen.mob@test.gov', 'Citizen@123', ['/citizen/dashboard', '/citizen/complaints', '/citizen/complaints/new', '/citizen/profile']),
        ]
        for email, pw, urls in role_checks:
            c = self.app.test_client()
            login_res = c.post('/auth/login', data={'login_id': email, 'password': pw}, follow_redirects=False)
            self.assertEqual(login_res.status_code, 302)
            for u in urls:
                r = c.get(u)
                self.assertEqual(r.status_code, 200, msg=f'Role page failed: {u}')
                body = r.get_data(as_text=True)
                self.assertIn('class="mobile-dashboard-header"', body)
                self.assertIn('class="mobile-sidebar-trigger"', body)


if __name__ == '__main__':
    unittest.main()
