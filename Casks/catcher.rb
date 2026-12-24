cask "catcher" do
  version "0.0.4"

  on_arm do
    sha256 "6d26715d24e74ab20a1f74185c64d6906dbc8b4a23d616732bf49028c8875ad5"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-arm64.zip"
  end
  on_intel do
    sha256 "b43b7c998da67f9302d7ed7d1d557c69a033a5d9d3f8cd5883920a1e28fb0051"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-x64.zip"
  end

  name "Catcher"
  desc "Local dictation, quick prompts and keyboard navigation"
  homepage "https://github.com/apotenza92/catcher"

  depends_on macos: :sonoma

  app "Catcher.app"

  zap trash: "~/Library/Caches/com.apotenza.InputRouter"
end
