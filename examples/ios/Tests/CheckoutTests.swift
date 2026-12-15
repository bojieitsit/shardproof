import Testing
import XCTest

private struct Cart {
    let prices: [Int]
    var total: Int { prices.reduce(0, +) }
    var shipsFree: Bool { total >= 5000 }
}

final class CartTests: XCTestCase {
    func testEmptyCart() {
        XCTAssertEqual(Cart(prices: []).total, 0)
    }

    func testTwoItems() {
        XCTAssertEqual(Cart(prices: [700, 300]).total, 1000)
    }
}

@Suite("Shipping")
struct ShippingTests {
    @Test("Free shipping starts at $50")
    func threshold() {
        #expect(Cart(prices: [5000]).shipsFree)
    }

    @Test("Smaller orders pay for shipping", arguments: [1000, 4999])
    func paidShipping(cents: Int) {
        #expect(!Cart(prices: [cents]).shipsFree)
    }
}
