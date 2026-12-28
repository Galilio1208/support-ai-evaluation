-- Management review after holdout scoring. Nothing here changes the choice.
-- Class totals expose the split between secure and ordinary human review.
create view routing as
select model, policy, label,
       count(*) as cases,
       sum(outcome = 'correct') as correct,
       sum(route = 'answer' and outcome <> 'correct') as false_answers,
       sum(route = 'abstain') as general_review,
       sum(route = 'escalate') as secure_review
from decisions
group by model, policy, label;

-- Compare the same question under both policies. Assess just the new replies.
-- The runner verifies the pairing and that no existing answer has changed.
create view pairs as
select l.model, l.case_id, l.route as locked_route, p.route as permissive_route,
       p.outcome as permissive_outcome,
       l.question = p.question and l.label = p.label and l.expected_id = p.expected_id
         and l.candidate = p.candidate and l.strength = p.strength as same_input_and_match,
       l.route = 'abstain' and p.route = 'answer' as added
from decisions l
join decisions p on p.case_id = l.case_id and p.model = l.model
where l.policy = 'locked' and p.policy = 'permissive';

create view incremental as
select model, count(*) as paired_cases, sum(added) as additional_replies,
       sum(added and permissive_outcome = 'correct') as additional_correct,
       sum(added and permissive_outcome <> 'correct') as additional_errors,
       sum(added and permissive_outcome = 'wrong article') as wrong_article,
       sum(added and permissive_outcome = 'unsupported answer') as unsupported,
       sum(added and permissive_outcome = 'restricted answer') as restricted
from pairs
group by model;
