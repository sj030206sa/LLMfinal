import sys,unittest
def dev_only(suite):
 for item in suite:
  if isinstance(item,unittest.TestSuite):
   yield from dev_only(item)
  elif not item.id().endswith(".test_real_data"):
   yield item
if __name__ == "__main__":
 suite=unittest.TestSuite(dev_only(unittest.defaultTestLoader.discover("tests")))
 sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())

