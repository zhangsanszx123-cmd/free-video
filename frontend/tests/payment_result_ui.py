"""Mocked payment result checks. Vite :5178, Python Playwright; no real payments.
Run: python -P frontend/tests/payment_result_ui.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_regression import UIRegression, BASE, expect


class PaymentResultUI(UIRegression):
    def tearDown(self):
        self.page.unroute_all(behavior='ignoreErrors')
        super().tearDown()

    def open_result(self, handler):
        self.calls = []

        def status(route):
            self.calls.append(route.request.url)
            handler(route)

        self.page.route('**/api/pay/orders/test-order', status)
        self.page.clock.install()
        self.page.goto(BASE + '/pay/result?out_trade_no=test-order')

    def test_pending_stops_and_manual_retry_can_confirm_payment(self):
        state = dict(status='pending', expired=False)
        self.open_result(lambda r: r.fulfill(json=state))
        expect(self.page.get_by_role('heading', name='正在确认支付结果…')).to_be_visible()
        self.page.clock.fast_forward(15001)
        expect(self.page.get_by_role('heading', name='订单待支付，暂未查询到付款')).to_be_visible()
        count = len(self.calls)
        self.page.clock.fast_forward(60000)
        self.assertEqual(len(self.calls), count)
        state.update(status='paid', plan_name='月卡会员', membership_expires_at='2027-01-05T00:00:00Z')
        self.page.get_by_role('button', name='重新查询付款结果').click()
        expect(self.page.get_by_role('heading', name='支付成功，会员已开通')).to_be_visible()

    def test_expired_order_stops_immediately(self):
        self.open_result(lambda r: r.fulfill(json=dict(status='pending', expired=True)))
        expect(self.page.get_by_role('heading', name='未支付，订单已超时')).to_be_visible()
        self.page.clock.fast_forward(60000)
        self.assertEqual(len(self.calls), 1)
        self.page.set_viewport_size(dict(width=390, height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_stalled_request_times_out_and_can_retry(self):
        held = []
        self.open_result(lambda r: held.append(r))
        self.page.wait_for_timeout(50)
        self.page.clock.fast_forward(8001)
        expect(self.page.get_by_role('heading', name='查询订单失败')).to_be_visible()
        expect(self.page.get_by_text('查询超时，请稍后重新查询。暂时无法确认付款状态。')).to_be_visible()
        self.page.route('**/api/pay/orders/test-order', lambda r: r.fulfill(json=dict(status='pending', expired=True)))
        self.page.get_by_role('button', name='重新查询付款结果').click()
        expect(self.page.get_by_role('heading', name='未支付，订单已超时')).to_be_visible()

    def test_network_error_is_not_reported_as_unpaid(self):
        self.open_result(lambda r: r.abort())
        expect(self.page.get_by_role('heading', name='查询订单失败')).to_be_visible()
        expect(self.page.get_by_role('heading', name='订单待支付，暂未查询到付款')).to_have_count(0)

    def test_error_after_pending_response_also_stops_spinner(self):
        def status(route):
            if len(self.calls) == 1:
                route.fulfill(json=dict(status='pending', expired=False))
            else:
                route.abort()
        self.open_result(status)
        expect(self.page.get_by_role('heading', name='正在确认支付结果…')).to_be_visible()
        self.page.clock.fast_forward(2001)
        expect(self.page.get_by_role('heading', name='查询订单失败')).to_be_visible()
        count = len(self.calls)
        self.page.clock.fast_forward(60000)
        self.assertEqual(len(self.calls), count)

    def test_paid_and_refund_states_still_stop_polling(self):
        for status, title in [('paid', '支付成功，会员已开通'), ('refund_required', '已收到付款，等待退款')]:
            with self.subTest(status=status):
                self.open_result(lambda r: r.fulfill(json=dict(status=status, expired=True, plan_name='月卡会员')))
                expect(self.page.get_by_role('heading', name=title)).to_be_visible()
                count = len(self.calls)
                self.page.clock.fast_forward(60000)
                self.assertEqual(len(self.calls), count)

    def test_leaving_page_stops_polling(self):
        self.open_result(lambda r: r.fulfill(json=dict(status='pending', expired=False)))
        expect(self.page.get_by_role('heading', name='正在确认支付结果…')).to_be_visible()
        self.page.get_by_role('link', name='返回定价页').click()
        count = len(self.calls)
        self.page.clock.fast_forward(60000)
        self.assertEqual(len(self.calls), count)


if __name__ == '__main__':
    suite = unittest.TestSuite(PaymentResultUI(name) for name in PaymentResultUI.__dict__ if name.startswith('test_'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
