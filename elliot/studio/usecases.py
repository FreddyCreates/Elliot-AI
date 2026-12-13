"""Practical, versioned recipes compiled to the same approved Python DAG runtime.

Examples are labelled sample inputs. No recipe claims to fetch business records,
run a model benchmark, or make a financial or causal decision for the operator.
"""
from copy import deepcopy
from . import workflow
from .tools import numbers


CATALOG = [
    {
        'id': 'budget-variance', 'name': 'Budget variance', 'category': 'Operations',
        'description': 'Compare planned and actual line-item totals, then quantify the absolute and percentage variance.',
        'required_inputs': ['values', 'baseline'],
        'outputs': ['Planned total', 'Actual total', 'Total variance', 'Line-item statistics'],
        'example': {'goal': 'Compare planned and actual installation costs', 'baseline': [1200, 800, 450, 300], 'values': [1300, 820, 470, 310], 'evidence': 'Sample USD line-item costs: labor, freight, lodging, supplies. Lists represent the same scope.'},
    },
    {
        'id': 'latency-slo', 'name': 'Latency and SLO', 'category': 'Engineering',
        'description': 'Compare two latency samples, calculate the selected percentile, and identify measurements above your SLO.',
        'required_inputs': ['values', 'baseline', 'limit'],
        'outputs': ['Mean latency change', 'Sample percentile', 'SLO exceedances', 'Baseline and current statistics'],
        'example': {'goal': 'Audit API latency after the release', 'baseline': [180, 200, 240, 220], 'values': [120, 240, 310, 180], 'limit': 250, 'percentile': 95, 'evidence': 'Sample response times in milliseconds. SLO breaches are strictly above 250 ms.'},
    },
    {
        'id': 'model-benchmark', 'name': 'Model benchmark analysis', 'category': 'AI evaluation',
        'description': 'Analyze measurements you collected from two models. Compare means and score distribution without running or billing an inference provider.',
        'required_inputs': ['values', 'baseline'],
        'outputs': ['Baseline and candidate averages', 'Mean difference', 'Candidate percentile', 'Measurement counts'],
        'example': {'goal': 'Compare supplied model evaluation scores', 'baseline': [0.72, 0.78, 0.81, 0.75], 'values': [0.79, 0.82, 0.85, 0.81], 'percentile': 50, 'evidence': 'Sample accuracy fractions on the same four evaluation groups. Descriptive comparison, not a significance test.'},
    },
    {
        'id': 'sales-trend', 'name': 'Sales trend', 'category': 'Business',
        'description': 'Summarize an ordered sales series and fit an ordinary least squares trend over equally spaced observation indices.',
        'required_inputs': ['values'],
        'outputs': ['Total and mean sales', 'Slope per observation', 'Fit R squared', 'Sample percentile'],
        'example': {'goal': 'Review the weekly sales trend', 'values': [12000, 13200, 12800, 14900, 15100, 16400], 'percentile': 50, 'evidence': 'Sample weekly revenue in USD. Ordered equally spaced weeks; descriptive trend, not a forecast.'},
    },
    {
        'id': 'quality-control', 'name': 'Quality threshold audit', 'category': 'Operations',
        'description': 'Inspect measurements against an upper tolerance, with exact breach indices and a sample percentile.',
        'required_inputs': ['values', 'limit'],
        'outputs': ['Measurement statistics', 'Breach indices and values', 'Exceedance fraction', 'Sample percentile'],
        'example': {'goal': 'Audit manufacturing deviation measurements', 'values': [0.2, 0.4, 0.1, 0.7, 0.3, 0.6], 'limit': 0.5, 'percentile': 95, 'evidence': 'Sample absolute deviation in millimeters. Upper tolerance 0.5 mm; equal values are within tolerance.'},
    },
    {
        'id': 'campaign-lift', 'name': 'Campaign comparison', 'category': 'Marketing',
        'description': 'Compare baseline and campaign-period measurements and report descriptive lift. This does not establish causation.',
        'required_inputs': ['values', 'baseline'],
        'outputs': ['Baseline and campaign means', 'Absolute and percentage change', 'Campaign percentile', 'Observation counts'],
        'example': {'goal': 'Compare daily leads before and during the campaign', 'baseline': [18, 22, 20, 24, 21], 'values': [25, 27, 24, 31, 28], 'percentile': 50, 'evidence': 'Sample daily lead counts over comparable windows. Other factors may explain the difference.'},
    },
]


def catalog():
    return [{**deepcopy(case), 'mode': 'workflow'} for case in CATALOG]


def _node(identifier, tool, **arguments):
    return {'id': identifier, 'tool': 'elliot_' + tool, 'arguments': arguments}


def compose(case_id, values, baseline=None, limit=None, percentile=95, goal=None, evidence=''):
    case = next((item for item in CATALOG if item['id'] == case_id), None)
    if case is None:
        raise KeyError('Use case not found')
    numbers(values)
    if 'baseline' in case['required_inputs']:
        numbers(baseline)
    elif baseline:
        raise ValueError('This use case does not accept baseline observations')
    if 'limit' in case['required_inputs']:
        numbers([limit])
    elif limit is not None:
        raise ValueError('This use case does not use a threshold')
    numbers([percentile])
    if not 0 <= percentile <= 100:
        raise ValueError('Percentile must be between 0 and 100')
    if case_id == 'budget-variance':
        if len(baseline) != len(values):
            raise ValueError('Budget comparisons require matching planned and actual line-item counts')
        nodes = [_node('baseline', 'summarize', values=baseline), _node('current', 'summarize', values=values),
                 _node('change', 'delta', baseline={'$ref': 'baseline.sum'}, current={'$ref': 'current.sum'})]
    elif case_id in ('model-benchmark', 'campaign-lift', 'latency-slo'):
        nodes = [_node('baseline', 'summarize', values=baseline), _node('current', 'summarize', values=values),
                 _node('percentile', 'percentile', values=values, percentile=percentile)]
        if case_id == 'latency-slo':
            nodes.append(_node('threshold', 'threshold', values=values, limit=limit))
        nodes.append(_node('change', 'delta', baseline={'$ref': 'baseline.mean'}, current={'$ref': 'current.mean'}))
    elif case_id == 'sales-trend':
        if len(values) < 2:
            raise ValueError('Trend analysis needs at least two ordered observations')
        nodes = [_node('current', 'summarize', values=values), _node('trend', 'trend', values=values),
                 _node('percentile', 'percentile', values=values, percentile=percentile)]
    else:
        nodes = [_node('current', 'summarize', values=values), _node('threshold', 'threshold', values=values, limit=limit),
                 _node('percentile', 'percentile', values=values, percentile=percentile)]
    graph = {'version': workflow.VERSION, 'nodes': nodes}
    waves = workflow.parse(graph)
    return {'use_case': case_id, 'name': case['name'], 'goal': goal or case['example']['goal'], 'evidence': evidence,
            'graph': graph, 'waves': [[node['id'] for node in wave] for wave in waves]}
