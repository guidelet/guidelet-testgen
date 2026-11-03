"""Export the testcase generator class model as UML XMI 2.1 XML."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).parent
DATA = json.loads((ROOT / 'candidate.json').read_text(encoding='utf-8'))
XMI = 'http://schema.omg.org/spec/XMI/2.1'
UML = 'http://schema.omg.org/spec/UML/2.0'
ET.register_namespace('xmi', XMI)
ET.register_namespace('uml', UML)


def xid(value: str) -> str:
    return re.sub(r'[^A-Za-z0-9_]', '_', value)


def element(parent, tag, kind, ident, **attributes):
    return ET.SubElement(parent, tag, {f'{{{XMI}}}type': f'uml:{kind}',
                                       f'{{{XMI}}}id': ident, **attributes})


root = ET.Element(f'{{{XMI}}}XMI', {f'{{{XMI}}}version': '2.1'})
model = element(root, f'{{{UML}}}Model', 'Model', 'model_testcase_generator',
                name='Testcase Generator')

# A package separates data/domain types from implementation classes when imported.
package = element(model, 'packagedElement', 'Package', 'pkg_testcase_generator',
                  name='Testcase Generator')
class_ids = {item['label']: 'class_' + item['id'] for item in DATA['types']}
type_names = set()
for item in DATA['types']:
    for attr in item.get('attributes', []):
        type_names.add(attr.get('type', 'String'))
    for method in item.get('methods', []):
        type_names.add(method.get('returns', 'void'))
        params = method.get('parameters', '')
        if ':' in params:
            type_names.add(params.split(':', 1)[1].strip())
type_names.difference_update(class_ids)
type_names.discard('void')
type_ids = {name: 'type_' + xid(name) for name in sorted(type_names)}
for name, ident in type_ids.items():
    element(package, 'packagedElement', 'PrimitiveType', ident, name=name)


def type_id(name):
    return class_ids.get(name, type_ids.get(name))


for item in DATA['types']:
    kind = 'DataType' if item['kind'] == 'record' else 'Class'
    cls = element(package, 'packagedElement', kind, class_ids[item['label']],
                  name=item['label'])
    if item['kind'] == 'abstract':
        cls.set('isAbstract', 'true')
    for index, attr in enumerate(item.get('attributes', []), 1):
        attrs = {'name': attr['name'], 'visibility': attr.get('visibility', 'private')}
        if type_id(attr.get('type')):
            attrs['type'] = type_id(attr['type'])
        element(cls, 'ownedAttribute', 'Property',
                f'attr_{item["id"]}_{index}', **attrs)
    for index, method in enumerate(item.get('methods', []), 1):
        operation = element(cls, 'ownedOperation', 'Operation',
                            f'op_{item["id"]}_{index}', name=method['name'],
                            visibility=method.get('visibility', 'public'))
        if method.get('abstract'):
            operation.set('isAbstract', 'true')
        raw_params = method.get('parameters', '')
        if raw_params:
            for parameter_index, part in enumerate(raw_params.split(','), 1):
                if ':' not in part:
                    continue
                param_name, param_type = (v.strip() for v in part.split(':', 1))
                attrs = {'name': param_name, 'direction': 'in'}
                if type_id(param_type):
                    attrs['type'] = type_id(param_type)
                element(operation, 'ownedParameter', 'Parameter',
                        f'param_{item["id"]}_{index}_{parameter_index}', **attrs)
        result_type = method.get('returns', 'void')
        if result_type != 'void':
            attrs = {'direction': 'return'}
            if type_id(result_type):
                attrs['type'] = type_id(result_type)
            element(operation, 'ownedParameter', 'Parameter',
                    f'return_{item["id"]}_{index}', **attrs)


def literal(end, name, value):
    kind = 'LiteralUnlimitedNatural' if name == 'upperValue' else 'LiteralInteger'
    element(end, name, kind, f'{end.get(f"{{{XMI}}}id")}_{name}', value=value)


def association(name, whole, part, whole_mult, part_mult, composite=False):
    ident = 'assoc_' + xid(name)
    a_id, b_id = ident + '_whole', ident + '_part'
    assoc = element(package, 'packagedElement', 'Association', ident,
                    name=name, memberEnd=f'{a_id} {b_id}')
    a = element(assoc, 'ownedEnd', 'Property', a_id, name=whole.lower(),
                type=class_ids[whole], association=ident)
    if composite:
        a.set('aggregation', 'composite')
    literal(a, 'lowerValue', whole_mult[0]); literal(a, 'upperValue', whole_mult[1])
    b = element(assoc, 'ownedEnd', 'Property', b_id, name=part.lower(),
                type=class_ids[part], association=ident)
    literal(b, 'lowerValue', part_mult[0]); literal(b, 'upperValue', part_mult[1])


association('ProblemApproach', 'Problem', 'Approach', ('1','1'), ('0','*'), True)
association('ApproachReferenceImpl', 'Approach', 'ReferenceImpl', ('1','1'), ('0','1'))
association('ProblemTestCase', 'Problem', 'TestCase', ('1','1'), ('0','*'))
# These associations are part of the generator's conceptual model. Their
# multiplicities are omitted in the PNG, so the XMI keeps them as dependencies.
dependencies = [
    ('Problem', 'TestModel', 'builds model'),
    ('TestModel', 'CoverageObligation', 'contains obligations'),
    ('CaseGenerator', 'TestModel', 'uses model'),
    ('CaseGenerator', 'CaseProposal', 'generates'),
    ('CaseCertification', 'CaseGenerator', 'receives proposals'),
    ('CaseCertification', 'ReferenceImpl', 'compares references'),
    ('CaseCertification', 'TestCase', 'accepts'),
    ('TestCase', 'CaseProposal', 'certifies proposal'),
    ('TestSuite', 'TestCase', 'contains certified cases'),
]
for index, (client, supplier, label) in enumerate(dependencies, 1):
    element(package, 'packagedElement', 'Dependency', f'dep_{index}',
            name=label, client=class_ids[client], supplier=class_ids[supplier])

ET.indent(root, space='  ')
output = ROOT / 'testcase-generator-visual-paradigm.xml'
ET.ElementTree(root).write(output, encoding='utf-8', xml_declaration=True)
print(output)
