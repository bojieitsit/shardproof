import SwiftUI

@main
struct CartApp: App {
    @State private var hasItem = false

    var body: some Scene {
        WindowGroup {
            VStack(spacing: 20) {
                Image(systemName: hasItem ? "cart.fill" : "cart")
                    .font(.largeTitle)
                    .accessibilityHidden(true)
                if hasItem {
                    Text("One item in your cart")
                        .accessibilityIdentifier("cart.item")
                } else {
                    Text("Your cart is empty")
                        .accessibilityIdentifier("cart.empty")
                }
                Button("Add item") { hasItem = true }
                    .buttonStyle(.borderedProminent)
                    .accessibilityIdentifier("cart.add")
                    .disabled(hasItem)
            }
            .padding()
        }
    }
}
