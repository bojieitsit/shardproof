class ShardproofXcode < Formula
  desc "Find missing and duplicate XCTest and Swift Testing cases across CI jobs"
  homepage "https://github.com/bojieitsit/shardproof"
  url "https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b12/shardproof-xcode.pyz", using: :nounzip
  version "0.1.0b12"
  sha256 "4de5ea56a1a5ac2838ba7e55379066ee76ca0417ceb5f7c0a61afc8b53a81a06"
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
