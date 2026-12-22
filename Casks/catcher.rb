cask "catcher" do
  version "0.0.2"

  on_arm do
    sha256 "3ec5b9f7ebfef46221d942ad94983563b571911f4e5cea0379d74e96824fb402"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-arm64.zip"
  end
  on_intel do
    sha256 "352eccc370e284e56593ef623fe3b3c40a572c1f8ba75efc372baf02c55e1fd3"

    url "https://github.com/apotenza92/catcher/releases/download/v#{version}/Catcher-v#{version}-macos-x64.zip"
  end

  name "Catcher"
  desc "Local dictation, quick prompts and keyboard navigation"
  homepage "https://github.com/apotenza92/catcher"

  depends_on macos: :sonoma

  app "Catcher.app"

  zap trash: "~/Library/Caches/com.apotenza.InputRouter"
end
