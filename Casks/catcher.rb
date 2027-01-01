cask "catcher" do
  version "0.0.5"

  on_arm do
    sha256 "192d1759c38be1fc4cbe4d2c34a82a77b4004474c7999d243c19b5cba9495798"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-arm64.zip"
  end
  on_intel do
    sha256 "f2e1efe5aa631934517099419ecc81bf5618d3d71ed9d664eb8bc15cfc199029"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-x64.zip"
  end

  name "Catcher"
  desc "Local dictation, quick prompts and keyboard navigation"
  homepage "https://github.com/apotenza92/catcher"

  depends_on macos: :sonoma

  app "Catcher.app"

  zap trash: "~/Library/Caches/com.apotenza.InputRouter"
end
