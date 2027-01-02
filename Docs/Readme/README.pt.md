# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Português | [Todos os idiomas](README.md)

Um sistema de simulação física de código aberto com aceleração por GPU para animação de tecidos de alta fidelidade e fluxos de produção offline.

O diagnóstico do Maya 2022 e 2025 coleta amostras da animação, executa um processo independente, verifica os resultados e reproduz os caches usando caminhos relativos ao projeto. Para validar o fluxo, ele aplica um deslocamento conhecido às posições. As duas compilações padrão funcionam sem CUDA e sem biblioteca de física.

## Instalação pelo ZIP no Windows

Uma única instalação do ZIP combinado atende ao Maya 2022 e ao 2025. Feche o Maya e mova as instalações antigas do PyrrhaPhysics para fora dos caminhos de busca de módulos. Extraia `PyrrhaPhysics.mod` e a pasta `PyrrhaPhysics` de um único ZIP diretamente em `Documents\maya\modules`. Inicie o Maya e carregue `PyrrhaMaya` no gerenciador de plug-ins. Use Python 3 no Maya 2022.

## Revisar e ajustar um plano

- Em **Simulação**, verifique a autocolisão de cada colisor e as distâncias iniciais. [Simule duas peças juntas](../../Docs/Layers.md) com materiais independentes e ajuste o atrito de cada peça com o colisor. Use **Seção de entrada e varredura de alvos…** para examinar a entrada, a retirada e a folga de cada lado da ponta do dedo. Atrito zero mantém o contato normal.
- Em **Restrições**, use **Puxar e soltar…** para verificar o alcance da preensão, os pesos, a área ponderada em repouso e as chaves de intensidade. Use **Liberar a faixa por segmentos…** para definir intervalos pelo comprimento em repouso. Em **Puxar e soltar…**, a opção [Folga de preensão…](../../Docs/ShotReview.md#grip-clearance) compara os vértices pintados com o colisor gravado. Antes de editar os pesos, filtre por distância e lado para visualizar uma área menor. Em um novo Goal, **Capturar pose simulada…** copia um alvo editável de um resultado físico montado para uma nova simulação. Em **Simulação**, a opção **Predefinição de faixa** ativa a convergência estrita, o MAS e a previsão de velocidade para todo o grupo de simulação. Mantenha a versão anterior e compare a forma da extremidade livre após a liberação.
- Em **Transferência**, [verifique a malha final](../../Docs/ShotReview.md) ou uma seleção de vértices ou faces. A opção **Diagnosticar pontos na janela de exibição…** mostra as distâncias de corte da câmera ativa. Crie uma prévia independente da correção de pose ou compare as UVs, os materiais e os pontos bloqueados. Antes de exportar uma pose corrigida, verifique a malha inteira em todo o intervalo afetado. Em **Saída**, use **Reler a última sequência ponto a ponto…** para reler as amostras.
- Em **Cache**, [localize a primeira entrada que mudou e consulte a duração da tarefa](../../Docs/Timing.md). A opção **Ir ao subpasso com mais iterações** leva ao subpasso com mais iterações de Newton. Uma simulação padrão a partir do repouso permite 100 iterações por subpasso. Em **Simulação**, selecione **Máx. 320 iterações** para aumentar o limite sem mudar a tolerância. A opção **Convergência estrita** já permite 320. Após alterar a simulação, refaça o cálculo completo. Se apenas a exibição mudou, verifique novamente a superfície exibida e atualize as saídas que dependem dela.
- Antes de editar, use as [ferramentas de inspeção](../../Docs/Inspections.md). **Diagnóstico da pega…** mostra o erro por ponto na versão montada. **Prévia do refinamento local…** compara a distribuição dos vértices adicionados. Use **Prévia dos pares…** antes de costurar e **Ver pares…** para uma costura salva. **Ordem local das camadas…** verifica uma região na direção externa indicada. As prévias preservam a malha e as costuras. A verificação inicial continua determinando se a tarefa pode ser enviada.

## Compilar no Windows x64

Use o CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) ou mais recente e as ferramentas do Visual Studio para desenvolvimento de aplicativos de desktop em C++. Execute estes comandos no PowerShell a partir da raiz do repositório.

### 1. Processo independente (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Módulo do Maya

Use o Maya 2022 ou 2025 com os cabeçalhos e as bibliotecas de importação do SDK. Se o Maya estiver fora do local padrão, defina `MAYA_LOCATION_2022` ou `MAYA_LOCATION_2025` na sessão atual do terminal.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Compile o processo independente uma única vez. Execute o bloco correspondente a cada versão do Maya que utilizar. Instale cada `.mll` no diretório do módulo da respectiva versão.

**Maya 2022**

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/worker --config Release --prefix build/stage/2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

**Maya 2025**

```powershell
cmake --preset maya2025
cmake --build --preset maya2025
cmake --install build/worker --config Release --prefix build/stage/2025
cmake --install build/maya2025 --config Release
ctest --preset maya2025 --output-on-failure
```

Após editar os scripts Python, execute `./Tools/Install-MayaScripts.ps1` para atualizar os dois módulos. Adicione `-MayaVersion 2025` para atualizar apenas o Maya 2025.

O teste básico do Maya usa `mayapy` para carregar, descarregar e recarregar o plug-in preparado e comparar sua versão com a do processo independente instalado. Para testar com um projeto existente do Maya, passe `-DPYRRHA_TEST_PROJECT="<project root>"` ao configurar `maya2022` ou `maya2025`. O diretório deve conter `workspace.mel`.

Para testar o módulo de forma interativa, adicione `build/stage/2022` ou `build/stage/2025` a `MAYA_MODULE_PATH` antes de iniciar a sessão do Maya. Execute o código a seguir no Python Script Editor do Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Depois de carregar `PyrrhaMaya` na interface do Maya, outras ferramentas podem abrir o Physics Manager ou trazê-lo para frente com `maya.cmds.pyrrha_physics_tools()` em Python ou `pyrrha_physics_tools;` em MEL. O comando não aceita argumentos.

Outra opção é usar `./Tools/Open-Maya2022.ps1 -Project "<project root>"` ou `./Tools/Open-Maya2025.ps1 -Project "<project root>"` para abrir uma sessão isolada do Maya com o módulo preparado e o Physics Manager. Adicione `-Scene "scenes/example.mb"` para abrir uma cena confiável desse projeto. Use `-Textured -Camera PortraitCam` para recuperar uma vista salva se a cena contiver o nó de transformação da câmera correspondente. Use um [código de idioma do painel](../../Docs/Localization.md), por exemplo `-Language zh-TW`, para definir o idioma desta sessão. Use `-Frame 60` para inspecionar um quadro inteiro no intervalo de reprodução da cena. Se a cena tiver luzes, adicione `-SceneLights` para usá-las na janela de exibição. Para tecidos escuros, experimente `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` na configuração de cores padrão do Maya 2022. Essas opções afetam apenas a janela de exibição. Use `-Check` para verificar o carregamento em um processo de teste separado que termina após a verificação.

Ao carregar o plug-in, o Maya adiciona o botão **Pyrrha** à prateleira **Custom**. Clique no emblema vermelho para abrir ou trazer para frente o mesmo painel de **Pyrrha > Physics Manager**. A prateleira ativa continua selecionada. Se tiver removido a prateleira Custom, use o menu.

#### Idioma do painel

Abra **Pyrrha > Physics Manager**. O seletor de idioma na parte superior oferece [24 opções](../../Docs/Localization.md), entre elas o chinês simplificado e o tradicional. Na primeira abertura, o painel acompanha o idioma da interface do Maya. Se não houver tradução para esse idioma, o painel usa o inglês. O Maya memoriza a escolha. Quando o painel acoplado fica estreito, os nomes das guias são abreviados ou surge um seletor de página. Passe o ponteiro sobre uma guia abreviada para ver o nome completo.

A configuração vale para as oito páginas do Physics Manager. A mudança de idioma aparece na hora nas janelas de ajuste de um quadro, prévia da sequência, mapas da sequência e camadas de dobras. A seleção e os resultados que aguardam confirmação são mantidos. Os menus do Maya, o Attribute Editor, as ferramentas independentes e as mensagens originais do processo de cálculo podem usar outro idioma. Os nomes da cena, os comandos, os caminhos de cache e os símbolos das unidades permanecem inalterados.

### 3. Processo nativo opcional

Consulte a [compilação de desenvolvimento com CUDA](../../Docs/CudaDevelopment.md) para conhecer o solucionador isolado em C++20, os testes CUDA e o procedimento de preparação do módulo reservado aos desenvolvedores.

A [ferramenta de revisão de movimento](../../Docs/Motion.md) usa apenas a CPU e mede a estabilização e o movimento residual nos caches publicados, inclusive nos vértices selecionados da malha de saída.

### 4. Texturas de poses

Depois de montar um resultado físico, selecione **Pyrrha > Bake Pose Maps…**. A compilação do processo independente instala [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Essa ferramenta inspeciona as poses físicas selecionadas e gera mapas de normais no espaço tangente, máscaras de risco e medições de desvio da superfície para uma malha de baixa resolução correspondente.

Para ajustar uma malha receptora direta em um quadro, use **Ajustar um quadro…** após a inspeção. O [fluxo de trabalho de ajuste de pose estática](../../Docs/PoseFit.md) verifica os alvos capturados, a distância entre superfícies da mesma malha e o erro de ajuste. Revise os maiores erros e confirme a instalação para criar um deformador blendShape no Maya. A operação pode ser desfeita. O [processo de ajuste contínuo](../../Docs/FitClip.md) também pode publicar e reproduzir um intervalo de quadros ajustados individualmente. O modo opcional de verificação do movimento preserva os ajustes dos quadros inteiros e, entre as poses amostradas, verifica a distância em relação aos alvos capturados e às faces não adjacentes do tecido. Use **Ajustar e visualizar sequência…** para [ajustar um intervalo de quadros, reabrir um clipe e revisá-lo no Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) sem substituir a animação da malha receptora. Escolha **Mapas da sequência…** para [gerar mapas e visualizar uma sequência ajustada](../../Docs/ClipMaps.md#maya-window). O material é conectado à prévia independente. É possível desfazer a conexão em uma única ação.

Com dois ou mais mapas RGB16 prontos, use **Pyrrha > Normal Atlas…**. [Escolha a pose neutra](../../Docs/NormalAtlas.md#maya-window), revise as camadas e exporte uma sequência verificada com mapas de normais e de risco combinados. É possível preparar o atlas em uma cena vazia do projeto original. Ao exportar no Maya, a numeração das texturas começa em 0001. O manifesto emparelha cada quadro da cena com seu número de arquivo. Veja [como sincronizar um nó de arquivo](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Executar o diagnóstico

Carregue o módulo local conforme descrito acima. Em um projeto com o eixo Y para cima, selecione uma única malha triangulada editável e sem instâncias. Use **Pyrrha > Create Cloth**. A animação original permanece na forma de entrada intermediária. A forma resultante usa a mesma transformação. **Pyrrha > Physics Manager** mostra as relações entre os objetos da cena, o intervalo da simulação e a lista de caches. O Attribute Editor e o Physics Manager editam o mesmo nó do solucionador.

1. Abra **Simulação**, defina um intervalo de quadros inteiros incluindo os dois extremos e verifique a cena.
2. Execute o diagnóstico. O Maya coleta as amostras em pequenas etapas e restaura o tempo e a seleção originais. O processo independente soma 1 cm à coordenada Y global por quadro decorrido desde o início. A malha de origem permanece intacta.
3. Em **Cache**, monte a versão desejada. Alterne entre a entrada e o cache ou desfaça a montagem. Mover o controle deslizante de tempo nunca inicia o processo de cálculo. Compare as entradas para recalcular o hash das amostras sem criar uma tarefa.

Para simular duas peças no mesmo solucionador, [verifique a distância inicial entre elas e execute uma simulação conjunta](../../Docs/Layers.md#maya) no modo CUDA de **Simulação**. Monte o par resultante em **Cache** para examinar os dois lados do contato mais próximo.

Para inspecionar o tecido entre quadros, ative **Registrar subpassos** antes de executar uma simulação CUDA com pelo menos dois subpassos por quadro. Confira a estimativa de espaço em disco e monte o novo resultado **Reprodução dos subpassos ×N**. A seção [Reprodução e armazenamento](../../Docs/SubstepPlayback.md) aborda as tarefas individuais e conjuntas. A gravação fica desativada por padrão.

Na [verificação da superfície exibida](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), clique em **Dividir conforme o cache**. Mantenha **Posição no intervalo** em 0% para verificar os instantes registrados. Repita a verificação em 50% e 99% para examinar o ponto médio e o instante logo antes da próxima amostra. Por padrão, o tecido mantém a pose anterior enquanto os objetos animados podem continuar se movendo.

Se houver várias malhas de comparação, escolha uma em **Objeto da medição**. Selecione **Distância mínima** ou **Face de comparação** e clique em **Localizar pico ou distância mínima**. Use **Ir à amostra e selecionar** para localizar a face correspondente. É possível mudar de malha sem repetir a verificação.

Com uma versão que inclui subpassos já montada, vá até **Cache** e experimente **Interpolação linear entre subpassos**. A opção interpola linearmente as posições registradas sem repetir a simulação. Em uma versão conjunta, ela se aplica às duas peças ao mesmo tempo. Verifique os contatos novamente, pois o trajeto em linha reta pode atravessar um obstáculo. Montar uma versão desativa a opção. [Detalhes de reprodução](../../Docs/SubstepPlayback.md#between-recorded-poses)

Use **Cache → Comparar versões do cache…** para comparar dois resultados da mesma peça. Por padrão, a comparação usa quadros inteiros. Ative [Comparar subpassos registrados nas duas versões](../../Docs/SubstepPlayback.md#compare-shared-substeps) para usar apenas os instantes registrados nas duas versões. Por exemplo, gravações com 6 e 8 subpassos por quadro têm em comum os quadros inteiros e seus pontos médios. O gráfico mostra a primeira ultrapassagem do limiar e o vértice com maior desvio sem trocar os caches montados.

Compare primeiro a peça inteira. Selecione os vértices de preensão ou apoio na saída da simulação montada, clique em **Usar vértices selecionados** e compare novamente para ver os [picos locais e ultrapassagens de limiar](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). O salto até um pico mantém a seleção registrada. Clique em **Usar vértices selecionados** para substituí-la ou em **Voltar à malha inteira** para apagá-la.

A cena salva um caminho relativo ao projeto em `cache/pyrrha/<jobId>/`. Ao mover o projeto, mantenha o diretório completo. Cada tarefa individual publica um arquivo `result.json` ao terminar. Para os [resultados de simulações conjuntas em CUDA](../../Docs/Layers.md), mantenha juntos o diretório do grupo e os das duas peças. O arquivo compartilhado `complete.json` publica os dois resultados. As tentativas interrompidas ficam separadas. O atributo `pyrCache.outStatus` indica `cache`, `input` ou o motivo do retorno à entrada. Alterar o identificador ou a ordem dos triângulos impede a montagem. Consulte [configurações das simulações físicas e compatibilidade](../../Docs/PhysicalJobs.md) para conhecer os parâmetros de cada versão e as verificações de reprodução. Se faltar um arquivo ou um quadro for inválido, a reprodução volta à entrada animada.

**Versão de desenvolvimento.** Os identificadores de tipo de nó são temporários. Use apenas cenas de teste que possam ser descartadas. Antes de distribuir um plug-in ou recursos permanentes, obtenha identificadores atribuídos para o Maya. Escolha um caminho de projeto que o próprio Maya consiga abrir. Em algumas configurações do Windows, o Maya 2022 e o sistema operacional (OS) usam páginas de código diferentes.

## Simular uma peça de roupa

Prepare o [processo de cálculo CUDA opcional](../../Docs/CudaDevelopment.md). Depois de usar **Criar tecido**, abra o Physics Manager e confirme que o teste de CUDA detecta um dispositivo. As oito páginas são **Configuração**, **Materiais**, **Restrições**, **Simulação**, **Cache**, **Transferência**, **Saída** e **Depuração**.

1. Defina o intervalo e vá ao quadro inicial. Volte à animação de entrada. A forma desse quadro define a superfície inicial. A velocidade inicial é zero. Use triângulos não degenerados com os vértices ordenados no mesmo sentido.
2. Em **Configuração**, clique em **Vincular quadro de repouso**. A operação ignora a seleção e mantém os vértices fixos se a topologia não mudou. Em **Restrições**, selecione alguns vértices da peça e clique em **Fixar seleção** para mantê-los nas coordenadas globais do quadro de repouso. Se alvos animados ou outras restrições sustentarem o tecido, você pode pular a fixação de vértices.
3. Cada peça começa com um material físico novo. Em **Materiais**, você pode atribuir um nó existente na cena e verificar as peças afetadas antes de editá-lo no Attribute Editor. A opção **Só para esta peça** copia os valores e conecta somente esta peça à cópia. É possível desfazer a operação em uma única ação. A opção **Salvar como…** guarda uma cópia sem atribuí-la. As predefinições são valores iniciais sem calibração experimental. Edite a espessura total da peça em mm. A densidade superficial em g/m², o parâmetro de tração em Pa, o de cisalhamento e a rigidez à flexão em N·m são propriedades do material. O solucionador usa metade da espessura total para o contato.

   Para manter uma dobra, escolha o material na lista e experimente **Taxa de fluxo plástico** de 6/s, **Curvatura de escoamento** de 30/m e **Variação angular máx.** de 85°. Faça a dobra com um Goal e use quadros-chave para reduzir a intensidade até zero. Uma taxa de 0 mantém o tecido elástico. Se **Duração do fluxo plástico** for 0, os ângulos naturais podem evoluir ao longo de toda a tomada. Insira uma duração em s para manter esses ângulos após a modelagem inicial. A função [Plasticidade à flexão](../../Docs/PhysicalJobs.md#bending-plasticity) exige a compilação com o patch do solucionador CUDA.
4. Se quiser, selecione outra malha triangulada e animada e use **Criar colisor**. A distância inicial deve ser maior que a soma dos dois raios de contato. A cada subpasso, o processo de cálculo move uma superfície de contato flexível em direção ao alvo. O processo verifica o acompanhamento e mede a distância até a malha visível em cada amostra. Essas medições pontuais não garantem que a distância seja mantida entre as amostras. Em **Configuração**, escolha um colisor para ajustar o raio em mm ou o coeficiente de atrito (0.35 por padrão, zero para eliminar o atrito). Desmarque **Ativar costura** para excluir o modelo da captura sem apagá-lo. A opção **Selecionar malha** seleciona a malha de entrada. Em geral, mantenha **Autocolisão** ativada. Se a malha da mão animada for densa, verifique a folga entre os dedos durante toda a cena. Se houver folga suficiente, você pode desativar a autocolisão só nesse colisor. O contato com o tecido, a autocolisão do tecido e o contato com outros colisores continuam independentes. Verifique o movimento dos dedos durante todo o plano antes e depois da simulação.
5. Escolha **Simular tecido · CUDA** em **Simulação**, verifique a cena, execute a simulação e monte o resultado desejado em **Cache**. Ao alterar a flexão, a espessura ou os parâmetros compartilhados, repita a simulação para ver o efeito no movimento. As versões anteriores continuam disponíveis sem recálculo. Uma mudança de quadro nunca atualiza a versão armazenada.

Em **Simulação**, **Gravidade Y** define a aceleração vertical comum em m/s² (por padrão, -9.81, ou zero para eliminar a gravidade). Desmarque **Autocolisão** somente se for aceitável que a peça atravesse a si mesma. Os contatos externos permanecem ativos. Esses ajustes e os do colisor permanecem constantes durante a simulação. O seletor **Pré-condicionador** usa o método diagonal por padrão. Em malhas grandes, o MAS pode reduzir o tempo de cálculo, mas exige mais preparação e pode alterar as dobras. A lista em **Cache** mostra o método usado em cada resultado. A sobreposição de **Cache** mostra o raio e o atrito registrados, mesmo se os ajustes atuais mudarem. As versões anteriores continuam disponíveis para reprodução. A verificação das entradas marca os ajustes antigos do solucionador como desatualizados, pois as novas capturas também usam uma tolerância mais rigorosa para o sistema linear. Consulte [tarefas de simulação física](../../Docs/PhysicalJobs.md).

O valor padrão de **Simulação → Previsão de velocidade** é **Auto · Malhas grandes**. A previsão é ativada a partir de 32768 vértices de tecido. Em uma simulação conjunta, somam-se os vértices das duas peças. Os colisores ficam fora da contagem. Use **Sempre ativada** ou **Sempre desativada** para mudar o ajuste do grupo inteiro. A opção **Sempre desativada** restaura o método de cálculo original. A previsão exige a [compilação do solucionador CUDA com o patch aplicado](../../Docs/CudaDevelopment.md#velocity-prediction) e pode reduzir o número de iterações sem alterar os subpassos ou as tolerâncias. As dobras podem mudar de posição. Compare as versões em **Cache** antes de escolher uma.

Um único solucionador gerencia o intervalo, o número de subpassos e os colisores compartilhados. Selecione uma peça na cena ou no Physics Manager para simulá-la e revisar o resultado. Por padrão, cada peça é simulada separadamente. Use **Simular par…** para simular duas peças juntas. Os materiais físicos não têm efeito sobre os shaders de renderização.

## Iniciar sob a ação da gravidade

Depois de usar **Vincular quadro de repouso**, escolha **Simulação → Inicialização** para a peça ativa. O modo **Padrão** mantém a inicialização habitual sem tensão interna, com vértices fixos, alvos flexíveis ou costuras. Se a peça estiver apoiada no corpo, faça duas simulações CUDA independentes mantendo a forma inicial, o material, o movimento e a gravidade.

1. Ative o colisor. Para usar **Apenas contato**, libere os vértices fixos, remova todos os alvos flexíveis e desative as costuras. Isso gera uma simulação de referência com contato e sem tensão inicial.
2. Selecione **Sem queda**. Use **Verificar apoio inicial…** para verificar as distâncias e selecionar os vértices candidatos. Com a autocolisão ativada, use **Selecionar as duas faces mais próximas da peça** para examinar camadas próximas. Separe os pares com margem nula ou negativa. Repita a simulação. O processo de cálculo determina a tensão interna uma vez antes de avançar. As posições iniciais e a massa são mantidas. Os vértices livres ainda podem deslizar, subir e cair quando o apoio se afasta.
3. Monte cada versão em **Cache**. Examine **Ver métricas da simulação** e use **Selecionar componente** em uma linha que indique um pico. Se mudar as entradas, execute **Verificar entradas** e refaça a simulação para atualizar o estado do material.

Cada parte desconectada precisa de apoio. Nos contatos que sustentam a peça sobre o corpo, a distância inicial deve exceder a soma dos raios por uma margem positiva inferior a 0.5 mm. O ajuste pressupõe reações normais de compressão, sem depender do atrito. A opção **Sem queda** também aceita vértices fixados explicitamente. Para simular duas peças juntas, use **Padrão**. Consulte [configuração, diagnóstico e limites](../../Docs/SagFree.md).

Nas novas simulações com **Sem queda**, os termos positivos da tensão inicial que dependem do quadrado do comprimento das arestas são integrados implicitamente durante o movimento. Os caches anteriores de **Sem queda v1** continuam disponíveis para reprodução. Repita a simulação para usar a nova integração.

## Gerenciar vértices fixos

A seção **Vértices fixos**, no topo de **Restrições**, mostra quantos vértices estão fixos na peça atual. Clique em **Selecionar vértices fixos** para vê-los no Maya. Ajuste a seleção e clique em **Substituir pela seleção** para substituir todo o conjunto. A opção **Liberar vértices** libera todos os vértices fixos. As duas operações podem ser desfeitas e preservam o quadro de repouso, os pesos de acompanhamento e os nós de restrição. Se a topologia mudar, limpe o conjunto anterior, vincule a nova pose de repouso e selecione os vértices novamente. Repita a simulação para ver as alterações no cache.

No Python do Maya, use `cmds.pyrBindRest(cloth=cloth, restOnly=True)` para vincular só o quadro de repouso, `cmds.pyrSetFixedVertices(cloth=cloth)` para substituir o conjunto pela seleção e `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` para limpá-lo. Por compatibilidade, a chamada original `pyrBindRest` ainda vincula a pose de repouso e fixa a seleção em uma única operação. A opção `noFixed=True` libera todos os vértices fixos ao criar o vínculo.

## Animar restrições

Use a página **Restrições** ou o comando **Pyrrha > Create Constraint**. Selecione os vértices do tecido e escolha um tipo.

- A intensidade inicial de **Pin · Fixação elástica** é 1. Os pontos se mantêm próximos das coordenadas globais que tinham na criação. Os vértices fixados em **Restrições** têm prioridade.
- A intensidade inicial de **Attach · Aderência** é 1 e a de **Grab · Preensão** é 0. Nos dois casos, selecione um Locator, uma transformação ou uma junta sem instâncias e clique em **Usar seleção**. O vínculo usa a transformação do alvo no quadro de criação, mesmo que você o escolha em outro momento. Cada vértice mantém seu próprio deslocamento. Se um cache anterior válido estiver visível, a pose exibida fornece as posições de vínculo. Para Grab, **Multiplicador de rigidez da preensão** multiplica a rigidez apenas desta preensão por um fator de 1 a 4. Valores maiores podem aumentar o alongamento e o rebote ao soltar. Escolha um [modo de liberação](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) em **Puxar e soltar…**. As curvas quadrática e cúbica reduzem a intensidade mais cedo. A opção **Redução simétrica (curva S)** altera a intensidade devagar nas pontas e mais rápido no meio. Observe o rebote após a liberação. As chaves posteriores podem voltar a puxar o tecido. Para uma liberação definitiva, selecione **Manter a intensidade em zero após a liberação até F…**. A edição se estende até o fim da simulação. Verifique o intervalo antes de reativar a substituição. A função Desfazer restaura as chaves anteriores. Repita a simulação para ver o novo movimento.
- A restrição **Goal** acompanha os vértices de mesmo índice em uma malha triangulada animada independente. Selecione os vértices do tecido, crie o Goal, selecione a malha e clique em **Usar seleção**. Mantenha os mesmos índices de vértices e a mesma ordem dos triângulos nas duas malhas. Cada subpasso usa diretamente as coordenadas globais do alvo, sem deslocamento de vínculo. Use um Goal por forma, cada um com seus próprios pesos pintados e chaves de intensidade. Os efeitos dos alvos flexíveis sobrepostos se somam. As linhas verdes apontam para os vértices do alvo.
- A restrição **Surface · Aderência** acompanha uma malha triangulada animada independente, mesmo que a topologia seja diferente. Crie-a nos vértices selecionados da peça e escolha a malha com **Usar seleção**. A distância original é preservada. Ajuste **Deslocamento na normal** em mm se necessário. Com **Raio de deslizamento** em 0, o alvo permanece no ponto de vínculo. Um valor positivo permite deslocamento tangencial local em mm. Os anéis verdes indicam onde a força de restituição começa a atuar. Use raios pequenos em superfícies curvas e adicione um colisor separado para o contato. [Aderência à superfície e deslizamento](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- A intensidade inicial de **Hold · Apoio unilateral** é 0. Escolha um controle rígido com o eixo +Y local voltado para o lado livre. As alturas registradas no vínculo acompanham a translação e a rotação do controle. O tecido pode deslizar lateralmente ou se soltar para cima. Use **Puxar e soltar…** para aumentar a intensidade aos poucos durante a pose e mantê-la até o último quadro. Confira o contorno e use uma geometria de colisão separada para o contato. [Sustentar a barra de uma peça em movimento](../../Docs/ShotReview.md#hold-a-moving-hem)
- A opção **Acompanhamento da animação** faz a região selecionada acompanhar a malha de entrada animada. Preencha os pesos da seleção ou de toda a peça e ajuste a intensidade.

Use **Suspender a força** em Pin, Attach, Grab, Goal, Surface ou Hold para registrar cada passo com intensidade zero. A curva de animação, os pesos, o movimento do alvo e os contatos ficam intactos. O campo esmaecido mostra o valor salvo. Desmarque a caixa para restaurá-lo. Para cada comparação, verifique novamente as entradas e repita a simulação. Essa opção é salva em `pyrConstraint.muteStrength`, pode ser desfeita e vale para toda a gravação. Para soltar em um quadro específico, use a curva de intensidade.

Use **K** para criar uma chave de intensidade. Se a intensidade já estiver animada, editá-la no Physics Manager cria uma chave no quadro atual. Ajuste a curva no Graph Editor do Maya. A intensidade zero libera o alvo e mantém a velocidade simulada. Os pesos estáticos e as intensidades amostradas estão no intervalo [0, 1]. O produto dos dois multiplica a energia da restrição flexível de posição. Quando vários alvos atuam sobre um ponto, seus efeitos se somam. Verifique os erros de acompanhamento de cada alvo em `drives.csv`. O solucionador coleta uma amostra a cada subpasso. Se a ordem dos triângulos mudar, refaça o vínculo e defina novos pesos. Pintar pesos ou editar curvas não inicia a simulação.

### Costurar peças e soltar uma costura

Abra **Restrições → Stitch · Costura** ou **Pyrrha > Create Constraint > Stitch…**. Selecione uma cadeia aberta de arestas e clique em **Registrar lado A**. Selecione a segunda cadeia e clique em **Costurar em B**. Para dar um único ponto, escolha um vértice de cada lado. Por padrão, os dois lados precisam ter a mesma quantidade de pontos. Se as quantidades forem diferentes, ative **Por comprimento de arco** antes de criar a costura. Os dois lados não devem compartilhar vértices. Verifique as linhas azuis em **Depuração** e use **Inverter lado B** se elas se cruzarem.

Os fios só exercem tração. O valor de **Comprimento livre** é dado em mm e respeita a espessura do tecido quando a autocolisão está ativada. O tempo de **Atraso** é contado a partir do início da simulação. O parâmetro **Aperto** controla o fechamento e **Zíper** o distribui ao longo da costura. Um valor negativo de **Zíper** inverte a ordem. Um valor positivo de **Manutenção** indica quantos quadros após o fechamento a costura será solta. Com zero, a costura permanece fechada. A malha mantém a topologia original. Repita a simulação após a edição. Para costurar duas peças, use **Simular par…**. Defina a mesma plasticidade à flexão para as duas peças, ative a autocolisão em ambas e escolha a inicialização **Padrão**. Consulte [configurações de costura e comando](../../Docs/PhysicalJobs.md#stitching).

### Exibir restrições durante a reprodução

Em **Depuração**, ative **Mostrar restrições na vista** para a peça atual. Use um painel padrão do Viewport 2.0. Você pode mudar de guia, alterar a seleção ou reproduzir a animação sem ativar uma ferramenta de pintura.

- Os vértices fixos aparecem em vermelho e têm prioridade sobre as restrições flexíveis.
- O vértice atual de Pin aparece em amarelo. Quando ele se afasta da posição de vínculo no espaço global, uma cruz laranja marca essa posição e uma linha amarela tracejada a liga ao vértice.
- Para Hold, as linhas verdes mostram a altura que falta ao longo do eixo +Y local.
- Grab e Attach aparecem em verde. As linhas verdes contínuas ligam os vértices exibidos aos alvos atuais, incluindo os deslocamentos de vínculo. Uma linha tracejada vai do centro ponderado desses alvos à origem do controle. Se as extremidades coincidirem, a linha não será desenhada.
- Cada vértice com peso positivo tem um marcador. O brilho reflete o produto do peso pela intensidade atual. Um marcador vazado e pouco luminoso indica intensidade zero. Grupos densos usam pontos pequenos e losangos vazados. Use **Pintar pesos** para examinar um canal ou o mapa de acompanhamento da entrada.

A sobreposição usa os ajustes atuais na malha de simulação exibida. Depois de editar as restrições, refaça a simulação e monte um novo cache para atualizar o movimento. A sobreposição ignora os painéis com outra substituição de renderização. Ela se fecha com o Physics Manager e é redefinida ao abrir ou criar uma cena.

### Inspecionar ou atualizar um vínculo

Escolha um Pin, Attach, Grab ou Hold em **Restrições**. Use **Ir ao quadro de vínculo** para ir ao seu quadro original. Selecione a animação de entrada ou monte um cache adequado, depois clique em **Verificar vínculo**. Verifique a fonte, o quadro de amostra e os subpassos. No instante exato de uma amostra, você vê a pose gravada nesse instante. Entre amostras, por padrão, mantém-se a pose do subpasso anterior ou, em um cache comum, a do quadro inteiro anterior. Com a interpolação ativa, confira os dois instantes de origem e o fator de interpolação antes de usar a pose exibida. Um cache de uma simulação anterior pode ser útil se contiver a pose desejada.

A tabela mostra as distâncias em mm entre as posições globais salvas e o tecido exibido e indica o vértice com maior desvio. O cálculo do RMS usa os pesos pintados, exceto na linha referente à peça inteira. As duas últimas linhas comparam a pose exibida aos alvos atuais e propostos antes de aplicar a intensidade. Alterar o controle no quadro de vínculo pode deixar um deslocamento mesmo após atualizar os pontos. Selecione o alvo novamente apenas se desejar substituir também sua matriz inversa.

A opção **Atualizar posições de vínculo** substitui todas as posições desta restrição, inclusive as dos pontos com peso zero que podem ser pintados depois. O instante do vínculo, o alvo, os pesos, as chaves de intensidade e o cache montado são preservados. Use Desfazer e Refazer no Maya para alternar entre os dois conjuntos de posições. Essa alteração pode mudar as dobras e os contatos. Simule outra versão para comparar o movimento.

Em um script, leia o JSON retornado por `cmds.pyrRebindConstraint(constraint=node)`. Após revisar a medição, passe o valor de `token` como argumento `confirm` ao mesmo comando no mesmo quadro. O comando confere os dados antes de editá-los. Se a prévia estiver desatualizada, repita a verificação.

## Analisar um resultado ou uma falha

O seletor de qualidade altera apenas o número de subpassos por quadro. Os valores personalizados são preservados. O mesmo atributo pode ser editado no Attribute Editor. Se a simulação falhar, o Physics Manager identifica os erros conhecidos e permite ir ao instante e ao objeto indicados enquanto os identificadores originais continuarem válidos na cena. O cache anterior permanece montado.

Selecione uma versão de simulação física em **Cache** e clique em **Ver métricas da simulação** para consultar as tabelas opcionais de contatos e controles. A janela mostra os erros máximos de acompanhamento, as margens mínimas após descontar os raios de contato, a cobertura e os instantes de liberação. Compare a área ponderada em repouso e o erro RMS ponderado por área em malhas de densidades diferentes. Selecione o erro máximo ou o peso pintado correspondente e use **Selecionar componente** para localizar o vértice. Tabelas antigas podem não incluir as [colunas de área e peso](../../Docs/PhysicalJobs.md#drive-coverage). No Hold, as medidas de [deslocamento tangencial e afastamento do plano](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) mostram o movimento permitido em relação ao alvo móvel. Cada pico positivo pode ser localizado separadamente. Tabelas antigas podem não incluir essas medidas. Use **Medir intervalo selecionado** para isolar a sustentação ou a liberação. Se o canal passar por intensidades parciais e totais, o máximo na intensidade total também será exibido em separado. Em uma simulação conjunta, abra **Distância entre peças… → Métricas de controle por peça…** para localizar o vértice original em qualquer uma das duas peças. São amostras discretas do solucionador. Ir para um instante entre quadros não cria um quadro novo no cache. Os arquivos CSV são registros de diagnóstico independentes da verificação do cache de posições. As novas tarefas de simulação física com colisores incluem um [registro de contatos](../../Docs/ContactRecording.md) com os alvos e as posições observadas em quadros inteiros.

Use **Ver colisores** em **Cache** para examinar a versão **montada** no Viewport 2.0. O rótulo do botão identifica a gravação. Selecione um colisor e um quadro inteiro. O magenta indica a animação amostrada durante a tarefa e o ciano, a superfície simulada. As linhas amarelas mostram a diferença entre o alvo e a posição simulada. É possível ampliá-las sem alterar a escala real das duas superfícies nem o máximo indicado em mm. Na exibição dupla, cada aresta é dividida entre as superfícies. Use **Apenas o máximo** para isolar o maior vetor. Pressione **Q** para sair. Dados de contato ausentes ou corrompidos não invalidam o resultado do tecido.

## Pintar um mapa de pesos

Use **Pyrrha > Paint Weights** para escolher **Acompanhamento da animação** ou uma restrição específica da peça ativa. Cada entrada mostra o nome do nó e o alvo vinculado, se houver. Você também pode usar **Pintar pesos** na página **Restrições**. A ferramenta exibe os pesos temporariamente em tons de cinza sobre a saída da simulação no Viewport 2.0. Os conjuntos de cores, os materiais e o histórico de construção da malha permanecem intactos.

- O anel externo indica o raio em cm. O interno delimita a região de opacidade total. A atenuação segue as arestas da malha a partir do triângulo atingido. Use **Apenas vértices selecionados** para limitar as alterações aos vértices desta peça selecionados antes de ativar a ferramenta.
- Escolha substituir, adicionar (com valores positivos ou negativos) ou suavizar. Cada pincelada usa a maior cobertura alcançada em cada vértice. Mover o pincel devagar não acumula aplicações no mesmo ponto.
- Arraste para visualizar e solte para aplicar uma pincelada que pode ser desfeita em uma única ação. **Esc** cancela a pincelada atual. **Q** fecha a ferramenta e restaura a seleção. Mude de canal no Physics Manager. Após a edição, verifique o cache novamente. A ferramenta também é fechada ao iniciar uma captura.
- A seleção é restrita à saída da simulação. Isole o objeto para que outras geometrias da cena não atrapalhem a seleção.

## Transferir a simulação para uma malha de exibição

Selecione uma malha poligonal independente e vincule-a ao tecido com `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. O resultado preserva a ordem dos vértices, as UVs, os grupos de sombreamento e a animação do alvo. A correspondência de cada vértice é fixada no início da simulação. Sempre verifique a distância na malha final. Consulte [Transferência para uma malha de exibição independente no Maya](../../Docs/MayaWrap.md) para conhecer os comandos, os limites e o procedimento de validação.

## Exportar sequências de deformação

Use **Pyrrha > Export Deformation…** ou a página **Saída** do Physics Manager. Exporte o tecido com o cache montado ou a geometria de exibição. A exportação preserva os índices de polígonos e UV, a triangulação de cada amostra, as transformações e, opcionalmente, a entrada de vínculo. Consulte o [guia de sequências](../../Docs/Sequence.md) para conhecer os comandos do Maya, as regras de inspeção, o formato binário e o leitor independente em Python. O [guia do Alembic](../../Docs/Alembic.md) explica como converter o arquivo e fazer uma leitura de verificação independente com o interpretador Python incluído no Maya 2022 ou 2025. Use `Tools/Preview-Alembic.ps1 -MayaVersion 2022` ou `Tools/Preview-Alembic.ps1 -MayaVersion 2025` para examinar uma entrega verificada ou comparar duas lado a lado sem carregar o módulo Pyrrha no Maya.

## Tomada de validação com levantamento da barra

Com o worker nativo instalado, execute `Tests/Maya/hem_demo.py` com o mayapy do Maya 2022 ou 2025. Aponte `MAYA_MODULE_PATH` para o diretório de instalação temporária e `PYRRHA_TEST_PROJECT` para um projeto de teste descartável. O script gera uma camiseta com skinning, um tronco e um proxy animado da palma da mão. Por padrão, cada execução cria quatro cenas binárias em `scenes/HemLift_<id>` e um diretório correspondente em `data` com a lista de tarefas e as medições. O teste padrão usa 30 fps, seis subpassos por quadro e um fator de intensidade de 4000 para o controle do corpo. Esses parâmetros são específicos desta cena.

No quadro 87, compare a cena em que a barra é levantada com aquela em que é solta mais tarde. A terceira variante muda apenas a área coberta pelo pincel. O script verifica os alvos comuns em cada subpasso, o movimento depois que a mão solta a barra, o acompanhamento dos contatos, as somas de verificação de cada quadro e a reprodução ao reabrir as cenas. Execute `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` ou `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` para obter as capturas da janela de visualização. Execute o mesmo comando com `-Suite ContactView` na demonstração de quatro cenas para testar a exibição, o isolamento de falhas e a limpeza.

Para simular uma malha mais densa, adicione `--segments 4 --pair` ao comando mayapy. Cada aresta da malha em repouso é dividida em quatro segmentos (12462 vértices com o perfil padrão). O script executa as variantes livre e com levantamento da barra. Use `--method mas` para ativar o MAS em todas as variantes de uma nova demonstração. Os vértices originais da peça mantêm seus identificadores. Para permitir a comparação das entradas, o script registra o triângulo de origem, interpola os pesos de skinning e da gola e mantém índices próprios para as UVs. O pincel é avaliado em cada nova superfície após a estabilização do tecido. Confira a área coberta antes de comparar os movimentos. Quando o nvidia-smi está disponível, os relatórios de tempo incluem amostras do uso de memória **em todo o dispositivo**.

Execute `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` em uma instalação separada do Python com [NumPy](https://numpy.org/). A análise opcional compara as simulações independentes. Também mede o movimento dentro de um triângulo da malha de baixa resolução usando apenas a simulação de alta resolução. Este projeto não distribui o NumPy nem o carrega no Maya.

## Verificações adicionais

- Os testes de contrato do worker usam um interpretador Python 3.7+ separado com a biblioteca padrão. A compilação com `-DBUILD_TESTING=OFF` dispensa esse interpretador.
- O executável opcional `ClearanceProbe <job directory> <new.csv> [stride]` mede as distâncias de contato nos quadros inteiros salvos que contêm dados das duas superfícies. Ele verifica separadamente cada par de identificadores de triângulos retornado.
- Os testes do Maya criam subprojetos descartáveis. As suítes do CTest cobrem o grafo da cena, a amostragem, o tratamento de falhas, a execução assíncrona e o acesso aleatório.
- Para executar o teste opcional da interface gráfica, abra uma nova sessão do PowerShell e execute `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` ou `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. O teste abre e fecha uma sessão própria do Maya. Repita com `-Scale 1.5` para conferir a interface em outra escala. Use `-Suite Languages` para verificar todos os idiomas do painel, os layouts estreitos e as preferências salvas. Use `-Physics -Suite Environment` para testar a gravidade, os controles de contato e a comparação com as configurações registradas. Adicione `-Physics` à suíte completa para incluir CUDA e a reprodução dos contatos. Adicione `-Suite Paint` para testar a interação real no Viewport 2.0, as sobreposições e as malhas grandes. Logs e capturas permanecem no projeto de teste.
- Com `MAYA_MODULE_PATH` apontando para o módulo preparado para instalação, execute `Tests/Maya/benchmark.py` com o mayapy do Maya 2022 ou 2025. Como argumento opcional, indique um novo arquivo JSON para o relatório. O teste mede o tempo de diagnóstico de 100000 pontos, incluindo a entrada e saída (I/O) do sistema host.

## Organização do código-fonte

- `Source/CPP/PyrrhaCore` contém o código C++ compartilhado pelas duas compilações e independente do aplicativo host.
- `Source/CPP/PyrrhaWorker` contém o executável independente, compilado sem o Maya.
- `Source/CPP/PyrrhaBake` faz a inspeção na CPU, gera imagens PNG em espaço linear e realiza a verificação em lote.
- `Source/CPP/PyrrhaUipc` é o adaptador opcional em C++20 para a simulação nativa com CUDA.
- `Source/CPP/PyrrhaMaya` é o adaptador do Maya SDK. Ele é compilado sem as bibliotecas do solver.
- `Source/Python/pyrrha_physics` e `Source/MEL` contêm os scripts e modelos do Maya.
- `Packaging`, `cmake` e `Tests` contêm os arquivos de empacotamento do módulo, as regras de compilação e as verificações.

## Código de terceiros

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) é fornecido em um único arquivo de cabeçalho. A licença [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) é instalada no diretório de licenças do módulo.

O submódulo Git [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) tem uma revisão fixa para o worker opcional com CUDA. Execute o comando a seguir para obter essa revisão.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

O módulo preparado para instalação não inclui o libuipc. Os documentos [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE) e [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) do projeto de origem e as condições específicas de cada arquivo continuam válidos para esse código. Isso inclui a licença MPL-2.0 do solver de autovalores derivado do Eigen. O Maya SDK é uma dependência externa.
