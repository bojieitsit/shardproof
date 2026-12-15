import Testing
import XCUIAutomation

@MainActor
struct EmptyCart {
    @Test("The cart is empty on launch")
    func startsEmpty() {
        let app = XCUIApplication()
        app.launch()
        #expect(app.staticTexts["cart.empty"].waitForExistence(timeout: 5))
    }
}

@MainActor
struct AddItem {
    @Test("Add an item to the cart")
    func tapAddsItem() throws {
        let app = XCUIApplication()
        app.launch()
        let button = app.buttons["cart.add"]
        let item = app.staticTexts["cart.item"]
        try #require(button.waitForExistence(timeout: 5))
        try #require(!item.exists)
        button.tap()
        #expect(item.waitForExistence(timeout: 5))
        #expect(!button.isEnabled)
    }
}
