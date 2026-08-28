import requests
import pandas as pd
import gspread
import os
from datetime import datetime

# ==========================================
# 1. VARIÁVEIS DE CONFIGURAÇÃO (Preencha aqui)
# ==========================================
# Coloque o nome EXATO do arquivo JSON que está na mesma pasta
GCP_JSON_PATH = 'credenciais.json' 

# O nome EXATO da sua planilha do Google Sheets (como aparece lá no Drive)
PLANILHA_NOME = 'Planilha CoC HeadCount'

# O Token gerado no portal da Supercell
SUPERCELL_TOKEN = os.environ.get('SUPERCELL_TOKEN', 'COLE_SEU_TOKEN_AQUI_PARA_TESTE_LOCAL')

# A Tag do seu Clã. IMPORTANTE: O símbolo '#' deve ser substituído por '%23'
# Exemplo: Se sua tag for #ABC123, coloque '%23ABC123'
CLAN_TAG = '%232C8UROGOL' 


HEADERS = {'Authorization': f'Bearer {SUPERCELL_TOKEN}'}

# ==========================================
# 2. FUNÇÃO GENÉRICA DE EXTRAÇÃO
# ==========================================
def fetch_api(endpoint):
    """Bate na API da Supercell baseada no endpoint passado."""
    url = f'https://cocproxy.royaleapi.dev/v1/clans/{CLAN_TAG}{endpoint}'
    response = requests.get(url, headers=HEADERS)
    
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Erro na requisição {endpoint}: {response.status_code}")
        return None

# ==========================================
# 3. TRANSFORMADORES (O 'T' do ETL)
# ==========================================
def transformar_dados():
    print("Extraindo e cruzando dados...")
    
    # --- A. Dados Base dos Membros ---
    dados_cla = fetch_api('')
    df_base = pd.DataFrame(dados_cla.get('memberList', []))
    df_base = df_base[['name', 'tag', 'role', 'expLevel', 'trophies', 'donations', 'donationsReceived']]
    # Taxa de Doação (Métrica de Engajamento)
    df_base['TAXA_DOAÇÃO'] = round(df_base['donations'] / df_base['donationsReceived'].replace(0, 1), 2)
    # --- B. Dados da Guerra Atual ---
    dados_guerra = fetch_api('/currentwar')
    lista_guerra = []
    
    if dados_guerra and dados_guerra.get('state') != 'notInWar':
        for membro in dados_guerra.get('clan', {}).get('members', []):
            ataques = membro.get('attacks', [])
            qtd_ataques = len(ataques)
            estrelas = sum(atk.get('stars', 0) for atk in ataques)
            destruicao = sum(atk.get('destructionPercentage', 0) for atk in ataques)
            
            lista_guerra.append({
                'tag': membro.get('tag'), 
                'guerra_ataques': qtd_ataques, 
                'guerra_estrelas': estrelas,
                'guerra_destruicao_total': destruicao
            })
            
    df_guerra = pd.DataFrame(lista_guerra)
    
    # --- C. Dados da Capital (Raid Weekend) ---
    dados_capital = fetch_api('/capitalraidseasons?limit=1')
    lista_capital = []
    
    if dados_capital and dados_capital.get('items'):
        for membro in dados_capital['items'][0].get('members', []):
            lista_capital.append({
                'tag': membro.get('tag'), 
                # Mantido em minúsculo aqui para padronizar o rename no final
                'capital_ataques': membro.get('attacks', 0),
                'capital_ouro': membro.get('capitalResourcesLooted', 0) 
            })
            
    df_capital = pd.DataFrame(lista_capital)
    
    # --- D. Cruzamento de Dados (LEFT JOIN) ---
    df_final = df_base.copy()
    
    if not df_guerra.empty:
        df_final = pd.merge(df_final, df_guerra, on='tag', how='left')
    else:
        df_final['guerra_ataques'] = 0
        df_final['guerra_estrelas'] = 0
        df_final['guerra_destruicao_total'] = 0
        
    if not df_capital.empty:
        df_final = pd.merge(df_final, df_capital, on='tag', how='left')
    else:
        df_final['capital_ataques'] = 0
        df_final['capital_ouro'] = 0
        
    df_final.fillna(0, inplace=True)

    df_final['data_coleta'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    # --- E. Padronização e Tradução dos Cabeçalhos ---
    df_final = df_final.rename(columns={
        'name': 'NOME',
        'tag': 'TAG',
        'role': 'CARGO',
        'expLevel': 'NÍVEL',
        'trophies': 'TROFÉUS',
        'donations': 'DOAÇÕES',
        'donationsReceived': 'DOAÇÕES_RECEBIDAS',
        'guerra_ataques': 'ATAQUES_GUERRA',
        'guerra_estrelas': 'ESTRELAS_GUERRA',
        'guerra_destruicao_total': 'DESTRUIÇÃO_GUERRA', # Adicionado
        'capital_ataques': 'ATAQUES_CAPITAL',          # Corrigido
        'capital_ouro': 'OURO_CAPITAL',                # Adicionado
        'data_coleta': 'DATA_COLETA'
    })

    # --- F. Tratamentos de Texto ---
    # 1. Garante que as Tags também fiquem em maiúsculo
    df_final['TAG'] = df_final['TAG'].str.upper()

    # 2. Tradução de Cargos (já estava perfeito em maiúsculo)
    mapa_cargos = {'leader': 'LÍDER', 'coLeader': 'COLÍDER', 'admin': 'ANCIÃO', 'member': 'MEMBRO'}
    df_final['CARGO'] = df_final['CARGO'].map(mapa_cargos).fillna(df_final['CARGO'])

    return df_final

# ==========================================
# 4. CARGA NO SHEETS
# ==========================================
def carregar_no_sheets(df):
    print("Conectando ao Google Sheets...")
    gc = gspread.service_account(filename=GCP_JSON_PATH)
    planilha = gc.open(PLANILHA_NOME)
    
    # Apontando para a aba específica
    aba = planilha.worksheet("DADOS")
    
    valores_existentes = aba.get_all_values()
    linhas_reais = [linha for linha in valores_existentes if any(str(celula).strip() for celula in linha)]
    
    dados_para_inserir = []
    
    if len(linhas_reais) == 0:
        print("Planilha totalmente vazia detectada. Preparando cabeçalhos...")
        dados_para_inserir.append(df.columns.tolist())
    
    print("Preparando novos registros...")
    dados_para_inserir.extend(df.values.tolist())
    
    print("Enviando carga para o Sheets em lote...")
    aba.append_rows(dados_para_inserir)
    print("Sucesso! Dados consolidados inseridos na aba DADOS com cabeçalhos atualizados.")

# ==========================================
# ORQUESTRAÇÃO
# ==========================================
if __name__ == "__main__":
    df_final = transformar_dados()
    carregar_no_sheets(df_final)