class ShardproofXcode < Formula
  desc "Find missing and duplicate XCTest and Swift Testing cases across CI jobs"
  homepage "https://github.com/bojieitsit/shardproof"
  url "https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b3/shardproof-xcode.pyz", using: :nounzip
  version "0.1.0b3"
  sha256 "e3e083700bfee22dca9b9a83504a68990603bb91cb4ed4ade3e2f99c70d591dc"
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
