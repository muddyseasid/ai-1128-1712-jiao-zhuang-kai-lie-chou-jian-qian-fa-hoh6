from sklearn.naive_bayes import GaussianNB


def fit_crack_probability_estimator(features, pulltest_slip_outcomes):
    if features.ndim != 2 or len(features) != len(pulltest_slip_outcomes):
        raise ValueError('misaligned_training_rows')
    crack_probability_estimator = GaussianNB(var_smoothing=1e-4)
    crack_probability_estimator.fit(features, pulltest_slip_outcomes)
    return crack_probability_estimator
