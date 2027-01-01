import os
import unittest
from unittest.mock import patch

import pandas as pd

import app


class ChurnCorrelationTests(unittest.TestCase):
    def churn_chart_features(self, df):
        """Return the feature names on the churn chart, or None if it is not drawn."""
        with patch.object(app.sns, "barplot", wraps=app.sns.barplot) as barplot:
            visuals, files = app.generate_visuals(df)
        for path in files:
            os.remove(path)
        if not any(title.startswith("Top Correlated with") for title, _ in visuals):
            return None
        return list(barplot.call_args.kwargs["y"])

    def test_numeric_churn_is_not_its_own_predictor(self):
        df = pd.DataFrame({
            "Churn": [0, 1, 0, 1, 1, 0],
            "tenure": [20, 3, 30, 5, 9, 25],
            "bill": [50, 90, 40, 70, 95, 60],
        })
        self.assertEqual(self.churn_chart_features(df), ["tenure", "bill"])

    def test_yes_no_churn_still_works(self):
        df = pd.DataFrame({
            "Churn": ["No", "Yes", "No", "Yes", "Yes", "No"],
            "tenure": [20, 3, 30, 5, 9, 25],
        })
        self.assertEqual(self.churn_chart_features(df), ["tenure"])

    def test_no_chart_when_there_are_no_predictors(self):
        df = pd.DataFrame({"Churn": [0, 1, 0, 1, 1, 0]})
        self.assertIsNone(self.churn_chart_features(df))
    def test_missing_churn_values_are_handled(self):
        df = pd.DataFrame({
            "Churn": [0, 1, None, 1, 1, 0],
            "tenure": [20, 3, 30, 5, 9, 25],
        })
        self.assertEqual(self.churn_chart_features(df), ["tenure"])
    def test_no_chart_when_churn_is_constant(self):
        df = pd.DataFrame({
            "Churn": [1, 1, 1, 1, 1, 1],
            "tenure": [20, 3, 30, 5, 9, 25],
        })
        self.assertIsNone(self.churn_chart_features(df))


if __name__ == "__main__":
    unittest.main()