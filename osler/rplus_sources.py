"""Amostra curada de cadernos públicos R+; não é a incidência completa do banco."""

_BASE='https://www.fuvest.br/wp-content/uploads/'
PAPERS={
    'ECM26':(2026,'Especialidades Clínicas (ECM)','rm2026-prova-ECM-especialidades-clinicas.pdf'),
    'EPD26':(2026,'Especialidades Pediátricas (EPD)','rm2026-prova-EPD-especialidades-pediatricas-v2.pdf'),
    'EC126':(2026,'Cirurgia do Aparelho Digestivo (EC1)','rm2026-prova-EC1-especialidadescirurgicas-aparelhodigestivo.pdf'),
    'AA226':(2026,'Ano adicional em Ginecologia e Obstetrícia (AA2)','rm2026-prova-AA2-anosadicionais-obstetriciaeginecologia-v2.pdf'),
    'B25':(2025,'Especialidades Clínicas (B)','2024-12-01_rm2025_prova-especialidadesclinicas_grupo-b.pdf'),
    'D25':(2025,'Especialidades Pediátricas (D)','2024-12-01_rm2025_prova-especialidadespediatricas_grupo-d.pdf'),
    'F3225':(2025,'Ano adicional em Ginecologia e Obstetrícia (F32)','2024-12-01_rm2025_prova-aa_area-100-obstetriciaeginecologia_grupo-f32.pdf'),
}

# Apenas assunto central ou aplicação claramente relacionada à competência R1.
# A mesma questão não é replicada como uma contagem de incidência em diversos temas.
_ROWS=(
    ('Clínica Médica','Síndrome Coronariana Aguda',{'ECM26':[8],'B25':[96]}),
    ('Clínica Médica','Insuficiência Cardíaca Ambulatorial',{'ECM26':[18,112],'B25':[97]}),
    ('Clínica Médica','Cetoacidose Diabética e Estado Hiperglicêmico Hiperosmolar',{'ECM26':[20]}),
    ('Clínica Médica','Tromboembolismo Pulmonar',{'ECM26':[36]}),
    ('Clínica Médica','Sepse e Choque Séptico',{'ECM26':[62]}),
    ('Clínica Médica','AVC Isquêmico',{'ECM26':[101]}),
    ('Clínica Cirúrgica','Hérnias Inguinocrurais',{'EC126':[6]}),
    ('Clínica Cirúrgica','Diverticulite',{'EC126':[9]}),
    ('Clínica Cirúrgica','Queimaduras',{'EC126':[66]}),
    ('Clínica Cirúrgica','Cirurgia Bariátrica',{'EC126':[40,57,118]}),
    ('Pediatria','Alergia Alimentar',{'EPD26':[18,36]}),
    ('Pediatria','Imunodeficiências Primárias',{'EPD26':[29]}),
    ('Pediatria','Refluxo Gastroesofágico na Criança',{'EPD26':[31,90],'D25':[117]}),
    ('Pediatria','Pneumonia na Pediatria',{'EPD26':[46],'D25':[35]}),
    ('Pediatria','Meningite Bacteriana em Crianças',{'EPD26':[50]}),
    ('Pediatria','Cardiopatias Congênitas',{'EPD26':[54,104]}),
    ('Pediatria','Testes de Triagem Neonatal',{'EPD26':[25]}),
    ('Ginecologia e Obstetrícia','Hiperplasia & Câncer de Endométrio',{'AA226':[4,35],'F3225':[22,23]}),
    ('Ginecologia e Obstetrícia','HPV & Rastreio do Câncer de Colo',{'AA226':[23,24],'F3225':[10,28,37]}),
    ('Ginecologia e Obstetrícia','Tumores de Ovário',{'AA226':[21],'F3225':[14]}),
    ('Preventiva & Social','Medidas de Associação',{'ECM26':[57]}),
)


def public_sources(states):
    """Um assunto só é associado quando área e nome final são inequívocos.

    Referências indicam ocorrências, não volume disponível no cursinho.
    """
    from .models import normalize_path
    index={}
    for state in states:
        path=state['path']
        if len(path)<2 or state.get('is_leaf') is False or state.get('rollup') or state.get('historical_aggregate'):continue
        key=tuple(normalize_path([path[0],path[-1]]))
        index.setdefault(key,[]).append(path)
    result=[]
    for area,topic,refs in _ROWS:
        paths=index.get(tuple(normalize_path([area,topic])),[])
        if len(paths)!=1:continue
        references=[]
        for code,numbers in refs.items():
            year,name,filename=PAPERS[code]
            references.append({'label':f'FMUSP {year} · {name}','year':year,
                               'questions':list(numbers),'url':_BASE+filename})
        result.append({'path':list(paths[0]),'available':None,'references':references,'source':'Provas públicas FUVEST'})
    return result
