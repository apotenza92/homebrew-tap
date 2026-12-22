cask "catcher" do
  version "0.0.3"

  on_arm do
    sha256 "3bed0ab509902f1c06647259a21cef7535048d9b5d12983a95c698ea1c033509"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-arm64.zip"
  end
  on_intel do
    sha256 "de055491c1b266bf6bd8ca562001a7afe2bb36dce015f8c371acd515793429bc"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-x64.zip"
  end

  name "Catcher"
  desc "Local dictation, quick prompts and keyboard navigation"
  homepage "https://github.com/apotenza92/catcher"

  depends_on macos: :sonoma

  app "Catcher.app"

  zap trash: "~/Library/Caches/com.apotenza.InputRouter"
end
