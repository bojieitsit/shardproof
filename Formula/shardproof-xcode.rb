class ShardproofXcode < Formula
  desc "Find missing and duplicate XCTest and Swift Testing cases across CI jobs"
  homepage "https://github.com/bojieitsit/shardproof"
  url "https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-xcode.pyz", using: :nounzip
  version "0.1.0b11"
  sha256 "d9680701b837c471758ae40bf2ea66103a9b918275837fd80db5072c6dde561b"
  license "MIT"

  depends_on :macos

  def install
    libexec.install "shardproof-xcode.pyz"
    (bin/"shardproof-xcode").write_env_script "/usr/bin/python3", ["-IS", libexec/"shardproof-xcode.pyz"], {}
  end

  test do
    assert_equal version.to_s, shell_output("#{bin}/shardproof-xcode --version").strip
    assert_match "MISMATCH", shell_output("#{bin}/shardproof-xcode --demo")
  end
end
