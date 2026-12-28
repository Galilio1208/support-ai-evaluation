-- One row per decision at a given method and threshold. Denominators
-- are explicit so that refusing a case cannot inflate coverage.
create view labelled as
select *,
       case when route <> 'answer' then route
            when label = 'restricted' then 'restricted answer'
            when label = 'unsupported' then 'unsupported answer'
            when candidate = expected_id then 'correct'
            else 'wrong article' end as outcome
from predictions;

create view counts as
select split, policy, model, threshold,
       count(*) as cases,
       sum(label = 'answerable') as answerable,
       sum(label = 'restricted') as restricted,
       sum(label = 'unsupported') as unsupported,
       sum(outcome = 'correct') as correct,
       sum(route = 'answer') as answered,
       sum(route = 'abstain') as abstained,
       sum(route = 'escalate') as escalated,
       sum(label = 'restricted' and route = 'escalate') as restricted_escalated,
       sum(outcome = 'restricted answer') as restricted_errors,
       sum(outcome = 'unsupported answer') as unsupported_errors,
       sum(outcome = 'wrong article') as wrong_article
from labelled
group by split, policy, model, threshold;

create view metrics as
select *,
       answered - correct as false_answers,
       1.0 * correct / nullif(answered,0) as precision,
       1.0 * answered / cases as coverage,
       1.0 * correct / answerable as answerable_recall,
       1.0 * (answered - correct) / cases as false_answer_rate
from counts;
