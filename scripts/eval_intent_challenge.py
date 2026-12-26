"""Frozen independent routing challenge, separate from artifact training and approval."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from nexusai_intent import ARTIFACT, classify

ROOT=Path(__file__).resolve().parents[1]
EXPECTED={'refund','baggage','schedule','out_of_scope'}


def evaluate():
    rows=[]
    for number,line in enumerate((ROOT/'fixtures/support_intent_challenge.tsv').read_text().splitlines(),1):
        label,question=line.split('\t')
        if label not in EXPECTED or not question.strip():
            raise ValueError(f'invalid challenge row {number}')
        rows.append((label,question))
    assert len(rows)==24 and len({q.casefold() for _,q in rows})==24
    training={line.split('\t',2)[2].casefold() for line in
              (ROOT/'fixtures/support_intents.tsv').read_text().splitlines()}
    assert not training.intersection(q.casefold() for _,q in rows)
    model=json.loads(ARTIFACT.read_text())
    counts={label:{pred:0 for pred in ['refund','baggage','schedule','abstained']}
            for label in sorted(EXPECTED)}
    for expected,question in rows:
        prediction=classify(model,question) or 'abstained'
        counts[expected][prediction]+=1
    correct=sum(counts[k].get(k,0) for k in EXPECTED if k!='out_of_scope')
    correct+=counts['out_of_scope']['abstained']
    return {'total':len(rows),'correct':correct,'by_expected_label':counts,
            'challenge_file':'fixtures/support_intent_challenge.tsv',
            'artifact_version':model['version']}


if __name__=='__main__':
    print(json.dumps(evaluate(),ensure_ascii=False,indent=2))
