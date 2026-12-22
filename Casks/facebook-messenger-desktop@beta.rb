cask "facebook-messenger-desktop@beta" do
  version "1.5.0-beta.3"

  on_arm do
    sha256 "8f2fb8c658bf02727f52d0dda3c910c6d36e58cac4eef2511ad10a47ca08fe61"

    url "https://github.com/apotenza92/facebook-messenger-desktop/releases/download/v#{version}/Messenger-Beta-macos-arm64.zip"
  end
  on_intel do
    sha256 "86c7732fd2620ce4585fef9e218f4c9c69fe34a8563c5af39234b93edd47d615"

    url "https://github.com/apotenza92/facebook-messenger-desktop/releases/download/v#{version}/Messenger-Beta-macos-x64.zip"
  end

  name "Messenger Beta"
  desc "Desktop client for Facebook Messenger (Beta)"
  homepage "https://github.com/apotenza92/facebook-messenger-desktop"

  livecheck do
    skip "Updated by the Messenger release workflow"
  end

  depends_on macos: :monterey

  app "Messenger Beta.app"

  zap trash: [
    "~/Library/Application Support/Messenger-Beta",
    "~/Library/Caches/com.facebook.messenger.desktop.beta",
    "~/Library/Caches/com.facebook.messenger.desktop.beta.ShipIt",
    "~/Library/Preferences/com.facebook.messenger.desktop.beta.plist",
    "~/Library/Saved Application State/com.facebook.messenger.desktop.beta.savedState",
  ]
end
