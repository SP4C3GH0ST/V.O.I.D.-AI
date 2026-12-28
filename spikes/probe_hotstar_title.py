from void.control import browser

browser.look("hotstar.com")
after = browser.click("Harry Potter And The Sorcerer's Stone")
print(browser.describe(after, 30))
print("play buttons", [i.name for i in after.items if browser._PLAY_NAME.search(i.name)])
