cask "catcher" do
  version "0.0.1"

  on_arm do
    sha256 "773fb72e3a69c6d6b83cd8983859cdaece71aea03d62804aa907e924fba00627"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-arm64.zip"
  end
  on_intel do
    sha256 "99dec265446d40c0f283859d411e0001288c1f8781f03c705dd5f815b0a2a84b"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-x64.zip"
  end

  name "Catcher"
  desc "Local dictation, quick prompts and keyboard navigation"
  homepage "https://github.com/apotenza92/catcher"

  depends_on macos: :sonoma

  app "Catcher.app"

  zap trash: "~/Library/Caches/com.apotenza.InputRouter"
end
