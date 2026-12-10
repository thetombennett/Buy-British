"""Sub-categories and types for the larger shop pages (approved 9 Dec 2026).

Each page's "sections" are its sub-categories. A section is
    S(label, types, path=None, other=None)
- types: [(type label, regex), ...], matched in order against the product's
  "title | brand:<maker>" (lower case), so a product goes to the first type that fits.
- path:  a fallback regex on "category path | title | brand:<maker>", for products no
  type matched (e.g. a retailer's own "Coats & Jackets" category). "." catches everything.
- other: the type label for products placed by `path` (default "More <label>").

A page can set "match_order" (section labels) when the order products should be tried
in differs from the order the page shows them, e.g. spare parts named after a bike
model must be tried before the bike sections.

"tags" are extra filters that work across a page: [(label, regex, on)], where on is
"title" (title and maker) or "full" (also the category path).
"kids" (clothing) marks children's products, offered under "Who it's for".
"""


def S(label, types, path=None, other=None):
    return (label, path, types, other if other is not None else (f"More {label.lower()}" if types else ""))


# Words that, at the start of a title-only pattern, keep a match out of the drinks types.
NOT_FOOD_SIDE = r"^(?!.*(chutney|sauce|mustard|\bjam\b|cheese|chocolate|fudge|cake|vinegar|caramel|truffle|sweets|boiled|marmalade|salt\b|crisps|sorbet))"

FOOD = [
    S("Drinks", [
        ("Hot chocolate", r"hot chocolate|drinking chocolate|cocoa drink|hot choc\b|ovaltine|malt drink"),
        ("Beer, wine & spirits", NOT_FOOD_SIDE + r".*(\bgin\b|vodka|\brum\b|whisky|whiskey|\bwine\b|\bbeer\b|\bales?\b|lager|"
                                 r"\bcider\b|\bmead\b|liqueur|\bsake\b|brandy|vermouth|prosecco|sparkling wine|brewery|distill)"),
        ("Coffee", NOT_FOOD_SIDE + r".*(coffee|espresso|decaf|cafeti[eè]re|arabica|brand:rounton coffee)"),
        ("Tea", NOT_FOOD_SIDE + r".*(\btea\b|\bteas\b|teabag|tea bag|chai|rooibos|matcha|infusion|tisane|earl grey|chamomile|camomile|"
                r"green tea|sencha|darjeeling|assam|oolong|kukicha|brand:(tetrim teas|twinings|dragonfly tea|clipper))"),
        ("Juices & soft drinks", NOT_FOOD_SIDE + r".*(juice|cordial|kombucha|kefir water|water kefir|lemonade|\bcola\b|ginger beer|tonic|"
                                 r"sparkling|\bsoda\b|smoothie|squash|press[eé]|mojito|bellini|paloma|margarita|punch|"
                                 r"aperitivo|fruit drink|\bpop\b|brand:(botivo|piqi|belvoir|hip pop))"),
    ], path=r"beverages|\bdrinks?\b"),
    S("Chocolate, sweets & biscuits", [
        ("Chocolate", r"chocolate|truffle|praline|cacao|cocoa nib|cocoberry|rocky road|snowballs|ballotin|shards|choccy|choc\b|brand:(whitakers chocolates|booja booja|chococo|cocoa loco|montezuma)"),
        ("Biscuits & cakes", r"biscuit|cookie|shortbread|(?<!rice )cakes?\b(?!.*mix)|brownie|flapjack|tiffin|florentine|wafer|mince pie|"
                             r"christmas pudding|blondie|stollen|panettone|traybake|crumbles|melts\b|macaron|gingerbread"),
        ("Sweets & fudge", r"sweets?\b|fudge|toffee|caramel(?!.*(sauce|onion))|marshmallow|jelly(?! cubes)|\bgum\b|lolly|lollies|"
                           r"nougat|brittle|liquorice|candy|\bmints?\b|boiled|marzipan|honeycomb|cola bottles|creams\b|"
                           r"turkish delight|sherbet|bonbon"),
    ], path=r"sweets|confection|biscuits|chocolate"),
    S("Breakfast & spreads", [
        ("Nut butters & spreads", r"(almond|cashew|hazelnut|peanut|nut|seed|pistachio|coconut) butter|spread|tahini"),
        ("Cereals, muesli & granola", r"muesli|granola|cereal|porridge|\boats\b|bircher|flakes|hoops|puffed|bran\b"),
        ("Honey", r"honey(?!comb)"),
        ("Jams & marmalade", r"\bjam\b|marmalade|preserve|\bcurd\b|conserve|compote"),
    ], path=r"breakfast|cereal"),
    S("Meat, fish & dairy", [
        ("Meat-free", r"tofu|seitan|\btvp\b|soya mince|soya chunks|tempeh|mock meat|vegan (sausage|burger|mince|bacon|meatballs)"),
        ("Meat boxes", r"meat box|pork box|steak box|bbq pack|trimmings pack|breakfast box|family box|taster box|pig pork box|"
                       r"burger box|variety pack(?=.*sausage)|bbq box|barbecue box|protein box|cook's kit"),
        ("Charcuterie", r"salami|chorizo|nduja|pepperoni|bresaola|coppa|pancetta|p[âa]t[ée]\b|rillettes|croute|beer sticks|"
                        r"salumi|fromage de tete|jambon|meateors|charcuterie|biltong|jerky|terrine|grazing platter|"
                        r"brand:(bray cured|cobble lane|curing rebels|london smoke & cure)"),
        ("Bacon & ham", r"bacon|gammon|\bham\b|ham hocks?"),
        ("Sausages & burgers", r"sausage|chipolata|burger|black pudding|white pudding|hogs pudding|haggis|hot dog|meatballs?"),
        ("Beef", r"\bbeef\b|steak|wagyu|brisket|ribeye|rib-eye|sirloin|\brump\b|oxtail|picanha|short ribs?|chateaubriand|"
                 r"minced beef|beef mince|topside|c[oô]te de boeuf|tomahawk|bavette|onglet|ox cheeks?|calves liver|\bliver\b|grass fed"),
        ("Pork", r"\bpork\b|\bpig'?s?\b|spare ribs?|\bribs\b|pork belly|belly joint|boston butt"),
        ("Lamb & game", r"\blamb\b|mutton|venison|pheasant|\bduck\b|rabbit|goose|grouse|partridge|barnsley"),
        ("Chicken & turkey", r"chicken(?!.*(salt|seasoning|stock|rub))|turkey|poultry"),
        ("Fish & seafood", r"\bfish\b(?! sauce)|salmon|tuna|mackerel|\bcrab\b|prawn|lobster|oyster|mussel|caviar|anchov|"
                           r"sardine|seafood|kipper|haddock|trout|whelk|\bcod\b|scallop|brand:(ullapool smokehouse|sea sisters|exmoor caviar)"),
        ("Cheese", r"cheese(?!cake)|cheddar|\bbrie\b|stilton|camembert|halloumi|\bfeta\b|wensleydale|"
                   r"brand:(appleby creamery|cote hill|usk valley|feltham|usk valley dairy)"),
        ("Milk, butter & eggs", r"^(?!.*(coconut|cocoa|peanut|almond|cashew|shea)).*(\bbutter\b|\bmilk\b|\bcream\b|yoghurt|"
                                r"yogurt|\beggs?\b|\bkefir\b|cr[eè]me fra[iî]che|\bghee\b)|brand:salcombe dairy"),
    ], path=r"meat|poultry|seafood|\bfish\b|dairy|cheese"),
    S("Snacks", [
        ("Crisps & popcorn", r"crisps|popcorn|\bchips\b|puffs|corn snack|pretzel|crispies|pitta chips|tortilla chips"),
        ("Crackers & oatcakes", r"cracker|oatcake|crispbread|rice cakes?|drinks biscuit|breadstick|crostini"),
        ("Nuts, seeds & dried fruit", r"\bnuts?\b|almond|cashew|peanut|pistachio|walnut|hazelnut|brazils?\b|pine kernel|"
                                      r"\bseeds?\b|linseed|flaxseed|hemp|cranberries|\bdates?\b|raisin|sultana|currants|apricot|\bfigs?\b|prunes?|dried|"
                                      r"trail mix|goji|cherries|desiccated coconut|crystallised ginger|mango slices"),
        ("Snack bars", r"snack bar|\bbars?\b|\bbites\b|energy balls?|protein balls?"),
    ], path=r"snack"),
    S("Store cupboard", [
        ("Flour & baking", r"flour|baking|yeast|\bsugar\b|syrup|molasses|icing|cake mix|sponge mix|bread mix|crumble mix|"
                           r"pizza base mix|cornflour|cocoa powder|vanilla|xylitol|stevia|bicarbonate|custard|\bsuet\b|vegeset|"
                           r"glac[eé] cherries|sprinkles|potato starch|aquafaba|mixed peel|whipping cream|arrowroot|gelatine|agar"),
        ("Pasta, rice & grains", r"pasta|spaghetti|penne|fusilli|lasagne|macaroni|orzo|noodle|\brice\b|risotto|quinoa|"
                                 r"couscous|bulgur|bulgar|barley|amaranth|buckwheat|polenta|freekeh|millet|conchiglie|"
                                 r"casarecce|gigli|rigatoni|tagliatelle|linguine|orecchiette|girelle|riccioli|"
                                 r"strozzapreti|tortiglioni|maniche|ravioli|gnocchi|split peas|brand:(northern pasta co|the yorkshire pasta company)"),

        ("Tins, beans & pulses", r"^(?!.*\bolives?\b).*(\bbeans\b|chick ?peas|lentils?|pulses|tinned|in brine|in water|tomatoes|passata|"
                                 r"tomato puree|coconut milk|coconut cream|creamed coconut|jackfruit|banana blossom|beetroot|"
                                 r"\bpeas\b|sweetcorn|artichoke|fruit puree|apple puree|mincemeat)"),
        ("Oils & vinegars", r"\boils?\b|vinegar|balsamic|glaze|dressing|mirin"),
        ("Salt, herbs & spices", r"\bsalt\b|peppercorns?|\bpepper\b|spice|seasoning|\bherbs?\b|\brub\b|curry powder|paprika|"
                                 r"cumin|turmeric|cinnamon|garam|za'?atar|chilli flakes|dukkah|\bstock\b|bouillon|gravy|"
                                 r"broth|nutmeg|cloves|star anise|coriander|garlic granules|chip dust|korma mix|"
                                 r"basil|oregano|parsley|rosemary|\bsage\b|thyme|cardamom|\bginger\b|bay leaves|dill|mint leaves|"
                                 r"\bnori\b|seaweed|liquid aminos|brand:cornish sea salt"),
        ("Sauces, chutneys & pickles", r"sauce|ketchup|\bmayo|mustard|chutney|relish|pickle|piccalilli|pesto|paste|olives?\b|"
                                       r"cornichons?|sauerkraut|kimchi|\bdip\b|hummus|houmous|salsa|condiment|jalapeno|"
                                       r"capers?|tamari|\bsoy\b|miso|hot honey"),
        ("Soups & ready meals", r"\bsoup|curry|\bchilli\b|tagine|ready meal|meal kit|feasting kit|\bpies?\b|dahl|daal|\bdal\b|"
                                r"\bstew\b|\bpot\b|bombay potatoes|mac 'n'|pasta bake|masala|jalfrezi|rendang|saag|dhal|biryani|korma"),
        ("Bread & bakery", r"\bbread\b|\bloaf\b|\brolls?\b|bagel|\bwraps?\b|tortilla|pitta|naan|crumpet|muffin|scone|sourdough"),
    ], path=r".", other="More store cupboard"),
    S("Gift sets & hampers", [], path=r"$^"),  # placed by GIFT below, tried first
]
# Tried before everything else on the Food page (but meat boxes stay with meat).
FOOD_GIFT = S("Gift sets & hampers", [
    ("Gift sets & hampers", r"^(?!.*(meat box|pork box|steak box|bbq pack|breakfast box|family box|pig pork box)).*"
                            r"(\bgift|hamper|selection box|bundle|collection|tasting|taster|advent|letterbox|\btrio\b|\bduo\b|"
                            r"big brine|sampler|sample pack|subscription)"),
], other="")
FOOD[-1] = FOOD_GIFT
FOOD_MATCH = ["Gift sets & hampers", "Drinks", "Chocolate, sweets & biscuits", "Meat, fish & dairy",
              "Breakfast & spreads", "Snacks", "Store cupboard"]
FOOD_TAGS = [("Organic", r"organic", "title"), ("Vegan", r"\bvegan\b|plant[- ]based", "title"),
             ("Gluten-free", r"gluten[- ]?free|\bgf\b", "title"), ("Fairtrade", r"fair ?trade", "title")]

CLOTHING = [
    S("Tops", [
        ("Sweatshirts, hoodies & fleeces", r"sweatshirt|hoodie|hoody|hooded top|fleece(?!.*(jacket|lined))|1/4 zip|half zip|quarter zip|"
                                           r"midlayer|mid-layer|overhead|crew sweat"),
        ("Jumpers & cardigans", r"jumper|cardigan|\bcardi\b|knit(?!.*(hat|beanie|scarf|glove|sock|booties))|sweater|roll neck|"
                                r"turtle ?neck|crew neck(?!.*t-shirt)|pullover|tank top"),
        ("Shirts & blouses", r"^(?!.*(t-shirt|sweatshirt|tee shirt|tea shirt|polo)).*\bshirt\b|blouse|tunic|overshirt"),
        ("T-shirts & polos", r"t-shirt|\btee\b|tee shirt|tea shirt|polo|vest top|\btank\b|long sleeve top|\btop\b|raglan"),
    ], path=r"shirts & tops|> tops"),
    S("Coats & jackets", [
        ("Gilets & waistcoats", r"gilet|body ?warmer|waistcoat"),
        ("Waterproofs", r"waterproof|raincoat|rain jacket|cagoule|poncho|\bmac\b|smock|puddle ?(pack|suit)"),
        ("Coats & jackets", r"\bcoat\b|jacket|parka|blazer|bomber|anorak|harrington|puffer|shacket"),
    ], path=r"coats & jackets|outerwear"),
    S("Dresses & skirts", [
        ("Dresses", r"dress\b(?!ing)|pinafore|\bdresses\b|kaftan"),
        ("Skirts", r"skirt|skort"),
        ("Dungarees & jumpsuits", r"dungaree|jumpsuit|playsuit|boiler ?suit|romper(?!.*baby)"),
    ], path=r"dresses|skirts"),
    S("Trousers, jeans & shorts", [
        ("Shorts", r"\bshorts?\b"),
        ("Leggings", r"legging"),
        ("Trousers & jeans", r"trouser|jeans|chino|\bcords?\b|\bpants\b|\bslacks\b|culottes|pedal pushers"),
    ], path=r"trousers|jeans|shorts"),
    S("Nightwear & loungewear", [
        ("Pyjamas", r"pyjama|\bpjs?\b|nightdress|nightie|nightshirt|sleepwear"),
        ("Dressing gowns", r"dressing gown|\brobe\b|kimono(?! dress)"),
        ("Loungewear & tracksuits", r"lounge|tracksuit|track pant|jogger|loungers|comfies|onesie"),
    ], path=r"nightwear|loungewear|sleepwear"),
    S("Underwear & socks", [
        ("Socks & tights", r"\bsocks?\b|tights"),
        ("Underwear", r"\btrunks?\b|boxer|briefs?\b|knickers|\bbra\b|bralette|underwear|camisole|"
                      r"button through vest|ribbed vest|\bvests?\b(?! top)"),
    ], path=r"underwear|socks|> hosiery|brand:peper harow", other="Socks & tights"),
    S("Activewear & swimwear", [
        ("Swimwear", r"swimsuit|swim ?shorts|swimming|bikini|swim ?suit|rash vest|sunsuit|\bswim\b"),
        ("Activewear", r"activewear|running|training top|base ?layer|cycling jersey|sports bra|\bgym\b|yoga|"
                       r"hi-?vis|reflective(?!.*(bag|backpack|cover|light|band))"),
    ], path=r"activewear|sportswear|swimwear", other="Activewear"),
    S("Shoes & slippers", [
        ("Shoes & slippers", r"\bshoes?\b|slipper|\bboots?\b|loafer|brogue|sandal|espadrille|trainer|sneaker|\brunner\b|"
                             r"\bmules?\b|\bclogs?\b|insole|derby|sliders?\b|moccasin|slip[- ]on|sanda\b|flip[- ]?flops?"),
    ], path=r"> shoes|footwear", other="Shoes & slippers"),
    S("Accessories", [
        ("Hair accessories", r"hair clip|scrunchie|hair ?band|headband|bowband|hair tie|bobble(?! hat)|alice band"),
        ("Hats & scarves", r"^(?!.*(cushion|portrait|painting|\bprint\b)).*(\bhats?\b|\bcaps?\b|beanie|scarf|scarves|snood|balaclava|neck warmer|earmuff)"),
        ("Gloves", r"\bgloves?\b|mittens?|handwarmers?|wrist ?warmers?|hand warmers?"),
        ("Belts", r"\bbelts?\b|braces\b"),
        ("Jewellery & cufflinks", r"\brings?\b|necklace|earring|bracelet|bangle|pendant|jewel|anklet|brooch|cufflink|"
                                  r"tie ?pin|tie clip"),
        ("More accessories", r"keyring|key ring|coin holder|\btie\b|bow tie|umbrella|lanyard|sunglasses|pocket square|handkerchief"),
    ], path=r"accessories|hats|scarves|gloves|belts|jewellery"),
    S("Baby", [
        ("Babygrows & baby sets", r"babygrow|baby grow|sleepsuit|bodysuit|booties|\bbibs?\b|swaddle|baby .*set|romper"),
        ("Sleep bags, wraps & blankets", r"^(?!.*(portrait|painting|picnic)).*(sleep ?bag|cuddle wrap|muslins?|\bblankets?\b|comforter)"),
    ], other="Babygrows & baby sets"),
    S("More clothing", [], path=r"^clothing & accessories > clothing|^fashion|brand:(lyle & scott|kite clothing)", other=""),
]
CLOTHING_MATCH = ["Baby", "Accessories", "Shoes & slippers", "Underwear & socks", "Nightwear & loungewear",
                  "Activewear & swimwear", "Coats & jackets", "Dresses & skirts", "Trousers, jeans & shorts", "Tops", "More clothing"]
CLOTHING_KIDS = (r"baby, child & toys|\bbaby\b|toddler|\bkids?'?\b|children|\bboys?'?\b|\bgirls?'?\b|junior|infant|"
                 r"brand:(frugi|little green radicals|toby tiger|tots bots|snugtoes|piccalilly)")

HEALTH = [
    S("Gift sets", [
        ("Gift sets", r"gift|\bsets?\b|\bduo\b|collection|\btrio\b|bundle|\d+ ?pack|mixed pack|advent|kit\b|hamper"),
    ], other="Gift sets"),
    S("Bath & shower", [
        ("Body wash & shower gel", r"body wash|shower gel|shower cream|shower oil|shower\b|body cleanser|hand & body wash"),
        ("Shaving", r"shav(e|ing)|razor|beard"),
        ("Bath soaks & bombs", r"epsom|bubble bath|bath salt|bath soak|bath bomb|bath milk|bath powder|bathing milk|bath oil|"
                               r"bath float|\bsoak\b|bath\b(?!.*(towel|mat|brush))"),
        ("Soap bars", r"\bsoaps?\b(?!.*(nut|dispenser|dish|dog))|cleansing bar|body bar|hand blocks|off cuts|soap bar"),
    ], path=r".", other="More bath & shower"),
    S("Hands", [
        ("Hand wash", r"hand wash|handwash|liquid hand soap|hand soap|hand sanitiser|hand foam"),
        ("Hand cream", r"hand cream|hand lotion|hand balm|hand therapy|hand care|hand butter|hand & nail"),
    ]),
    S("Skincare", [
        ("Sun care", r"\bspf\b|sun ?screen|sun cream|after ?sun|sun lotion|self tan|tanning"),
        ("Face care", r"\bface\b|facial|serum|cleanser|toner|\beyes?\b|\bmask\b|moisturiser|day cream|night cream|micellar|"
                      r"exfoliat|cleansing (balm|oil|milk|gel)|beauty balm|\bsleep mask\b|collagen|retinol|blemish|make ?up (melt|remover)|"
                      r"cleansing gel|skin goals"),
        ("Body lotions & oils", r"body lotion|body butter|body cream|body oil|\blotion\b|moisturis|body milk|body mist|"
                                r"massage oil|(?<!bath )\boil\b|\bbutter\b|\bcream\b|\bbalm\b|\bsalve\b|skin salvation|aloe vera gel|scrub"),
    ]),
    S("Hair care", [
        ("Shampoo", r"shampoo"),
        ("Conditioner & treatments", r"conditioner|hair mask|hair serum|hair oil|scalp|hair mousse|styling|detangl|"
                                     r"haircare|hair care|dry shampoo|hair spray|pomade|hair wax"),
        ("Brushes & combs", r"\bcomb\b|hair ?brush|paddle brush"),
    ]),
    S("Oral care", [("Oral care", r"toothpaste|toothbrush|\bfloss|mouthwash|tooth|dental|tongue")], other="Oral care"),
    S("Deodorant", [("Deodorant", r"deodorant|antiperspirant|\bdeo\b")], other="Deodorant"),
    S("Period & intimate care", [("Period & intimate care", r"\bpads?\b|tampon|period|panty ?liners?|\bliners\b|menstrual|"
                                                              r"incontinence|intimate|condom|lubricant")], other="Period & intimate care"),
    S("Make-up & lips", [("Make-up & lips", r"lipstick|lip balm|\blips?\b|mascara|foundation|eyeliner|make-?up|blush|"
                                            r"concealer|\bnail|bronzer|eyeshadow|brow")], other="Make-up & lips"),
    S("Vitamins & wellbeing", [("Vitamins & wellbeing", r"vitamin|supplement|capsule|tablets|tincture|essential oil|"
                                                        r"aromatherapy|magnesium|\bcbd\b|pillow spray|sleep spray|roll[- ]on|"
                                                        r"probiotic|immune|gummies|herbal remedy|aloe vera juice|ashwag|ginkgo|extract|superfruit|"
                                                        r"concentrate|super tonic|pillow mist|to roll|diffuser|wellbeing")], other="Vitamins & wellbeing"),
    S("Accessories", [
        ("Body brushes, sponges & loofahs", r"loofah|sponge|body brush|sisal|pumice|konjac|exfoliating glove|nail brush|"
                                            r"face ?cloth|flannel|cotton buds|cotton pads|razor|foot file|bamboo buds|"
                                            r"make-?up pads|massage hand brush|\bwipes\b|moist tissues|tube squeezer|replacement heads"),
        ("Refill bottles", r"(aluminium|glass|amber|empty|refillable).*(bottle|pump|jar)|pump dispenser|soap dispenser|"
                           r"\bcontainer\b|\bbottle with pump\b"),
    ]),
    S("For dogs", [], path=r"\bdogs?\b|brand:shower blocks.*\b(dog|pet)\b", other=""),
]
HEALTH_MATCH = ["For dogs", "Gift sets", "Oral care", "Period & intimate care", "Deodorant", "Make-up & lips", "Hair care",
                "Hands", "Vitamins & wellbeing", "Accessories", "Skincare", "Bath & shower"]
# Keep "For dogs" from catching everything: it is tried first on the path pass only.

HOME = [
    S("Cleaning", [
        ("Laundry", r"laundry|clothes pegs|scent booster|washing powder|washing liquid|fabric conditioner|fabric softener|\bstains?\b|non-bio|\bbio\b.*(liquid|powder|capsule)|"
                    r"dryer ball|dryer egg|laundry egg|ecoegg(?!.*(towel|kitchen))|fabric refresher|nappy fresh|soap nuts|"
                    r"borax|soda crystals|wash bag for|colour catcher"),
        ("Washing up & dishwasher", r"washing[- ]?up|dishwash|dish wash|rinse aid|dish soap|dishwasher"),
        ("Bin bags, foil & wraps", r"\bbin\b|refuse|\bsacks?\b|liners?\b|freezer bags|food bags|drawstring bags|"
                                   r"multi purpose bags|\bfoil\b|cling|parchment|baking paper|air fryer paper|kitchen towel|"
                                   r"kitchen roll|facial tissues|\btissues?\b|toilet roll|toilet tissue|resealable bags"),
        ("Cloths, sponges & brushes", r"\bcloths?\b|sponges?|scourer|\bbrush\b|brushes|duster|rubber gloves|latex.*gloves|"
                                      r"\bmop\b|dustpan|squeegee|pot brush|wash up heads|scrubber"),
        ("Household cleaners", r"cleaner|(?<!room )(?<!pillow )\bspray\b|limescale|toilet|bleach|sanitiser|degreaser|descaler|\bfloor\b|glass cleaner|window|"
                               r"polish|bicarbonate|citric acid|white vinegar|cream cleaner|multi.?surface|disinfect|"
                               r"starter set|cleaning|oven|drain|odour|refill"),
    ], path=r"cleaning|household|laundry"),
    S("Kitchen & dining", [
        ("Cookware", r"brand:netherton foundry|\bpans?\b|\bwok\b|dutch oven|roasting|baking tray|casserole|skillet|"
                     r"\bknife\b|knives|chopping board|utensil|spatula|grater|peeler|baking tin|cake tin|whisk|rolling pin"),
        ("Tableware & napkins", r"\bmugs?\b|\bcups?\b|saucer|\bbowls?\b|\bplates?\b|cutlery|napkin|tablecloth|coaster|"
                                r"placemat|tea towel|\bjug\b|glasses\b|teapot|tea cosy|\btrinket\b|serving|egg (cup|holder|cosy)|carafe|"
                                r"tumbler|platter|\btray\b|\bdish\b|butter dish|salt & pepper|toast rack|dish rack|apron|"
                                r"spice rack|soap dish|\bscoop\b"),
        ("Food storage & lunch", r"lunch|\bbottle\b|flask|food storage|container|beeswax|food wrap|produce bag|bread bag|"
                                 r"compost (pail|caddy|bin)|storage jar|\bjars?\b|sandwich|snack bag|reusable wrap"),
    ], path=r"kitchen|dining"),
    S("Bedding & towels", [
        ("Bedding", r"duvet|pillow(?! spray)|\bsheets?\b|bedding|bedspread|quilt|pillowcase|mattress protector"),
        ("Towels", r"towel(?!.*(kitchen|tea|paper|unpaper))|bath mat|bath robe"),
    ], path=r"linens & bedding|bedding|bathroom|bed & bath"),
    S("Rugs & doormats", [
        ("Doormats", r"doormat|door mat"),
        ("Rugs & runners", r"\brugs?\b|runner|\bmat\b|kilim|dhurrie"),
    ], path=r"\brugs?\b|flooring"),
    S("Home decor", [
        ("Cushions & throws", r"cushion|\bthrows?\b|blanket"),
        ("Candles, incense & wax melts", r"candle|incense|wax melt|diffuser|\breed\b|room spray|oil burner|joss|smudge"),
        ("Decorations", r"decoration|ornament|bauble|garland|wreath|bunting|christmas tree|advent|tree topper|mistletoe|"
                        r"\bbell\b|hanging heart|nativity|stars?\b|angel|robin|reindeer|snowman|santa|festive|stocking|dove|christmas"),
        ("Cards, calendars & stationery", r"\bcards?\b|calendar|notebook|journal|pencil|\bpens?\b|wrapping paper|gift tag|"
                                          r"stationery|diary|planner|gift wrap|gift bags?|envelope|bookmark|writing set|twine|labels|jigsaw|puzzle"),
        ("More home decor", r"\bvase\b|frame|basket|\bclock\b|mirror|\blamp\b|lantern|light\b|chess|\bgame\b|sculpture|"
                            r"\bprint\b|poster|hanging|storage box|\bbox\b|draught excluder|door stop|ornament|bowl"),
    ], path=r"> decor|christmas|gift|candles"),
    S("Garden & wildlife", [
        ("Birds & wildlife", r"\bbirds?\b|feeder|nest box|hedgehog|bee hotel|insect|bug hotel|bat box|wildlife|butterfly|"
                             r"suet balls?|fat balls?|bird seed|nyjer|mealworm"),
        ("Seeds & growing", r"\bseeds?\b|seedball|\bgrow\b|growing|compost\b(?!.*(pail|caddy|bin))|plant food|fertili|bulbs?|"
                            r"wildflower|herb kit|seed bomb|propagat"),
        ("Planters & garden tools", r"planter|plant pot|\bpots?\b|garden|watering|trowel|secateur|kneeler|solar|hose|"
                                    r"gardening gloves|weeding|rake|spade"),
    ], path=r"> (lawn & )?garden|gardening|^garden"),
    S("Pets", [], path=r"^pets|\bdogs?\b|\bcats?\b|\bpets?\b|brand:(lily's kitchen|v dog|pawtato|denzel's)", other=""),
    S("Books", [], path=r"\bbooks?\b|cookbook|paperback|hardback|> books|brand:(penguin|bloomsbury|usborne|nosy crow|floris books|"
                       r"profile books|andersen press|scallywag press|little tiger press|wide eyed editions|head of zeus|"
                       r"gmc books|david & charles|saqi books)", other=""),
    S("More for the home", [], path=r".", other=""),
]
HOME_MATCH = ["Pets", "Books", "Garden & wildlife", "Cleaning", "Bedding & towels", "Rugs & doormats",
              "Kitchen & dining", "Home decor", "More for the home"]

OUTDOORS = [
    S("Paddleboards & watersports", [
        ("Paddles, leashes & spares", r"paddle\b(?!.*board)|leash|\bfins?\b|\bpump\b|repair kit|valve|carry strap|"
                                      r"sup bag|board bag|dry bag|kayak seat"),
        ("Paddleboards", r"paddle ?board|\bi?sups?\b|kayak"),
    ], path=r"sports equipment|water ?sports|paddle"),
    S("Tents & awnings", [
        ("Groundsheets, pegs & spares", r"groundsheet|footprint|\bcarpet\b|\bpoles?\b|pole section|\bpegs?\b|peg puller|"
                                        r"eyelets|channel|guy ?line|mallet|s hooks|door .*panel|tyre savers"),
        ("Tents & awnings", r"\btents?\b|awning|gazebo|shelter|porch|windbreak|\bcanopy\b(?!.*campervan)|"
                            r"knightwick|stafford|beckford|discovery|loopo|cocoon|abberley|kinver|apollo|cubo|bottom and top"),
    ], path=r"tents|awnings|shelters"),
    S("Campervan & caravan", [
        ("Campervan & caravan", r"campervan|caravan|motorhome|\bvw\b|\bt5\b|\bt6\b|transit|sprinter|ducato|\bblinds?\b|"
                                r"levell?ing|\bramps?\b|chock|aquaroll|hitch|mains lead|thermal|\bcovers?\b|sun canopy|"
                                r"dehumidifier"),
    ], other="Campervan & caravan"),
    S("Camping furniture", [
        ("Camping furniture", r"\bchairs?\b|\btables?\b|\bbed\b|stool|bench|cabinet|organiser|kitchen unit|storage box|"
                              r"folding drawer|wardrobe"),
    ], other="Camping furniture"),
    S("Camping kitchen", [
        ("Camping kitchen", r"\bbowls?\b|\bplates?\b|\bcups?\b|\bmugs?\b|cutlery|\bcook|stove|kettle|washing up|\bbin\b|"
                            r"bucket|toilet|olchem|olrinse|cool ?box|melamine|kitchen|water container|vacuum cup|cutting board|shower"),
    ], other="Camping kitchen"),
    S("Sleeping bags", [
        ("Sleeping bags", r"sleeping bag|\bpillow\b|mattress|air ?bed|sleeping mat|self[- ]inflating|blanko|blanket"),
    ], other="Sleeping bags"),
    S("Lights & safety", [
        ("Lights & safety", r"\blights?\b|\blamp\b|\bled\b|torch|reflective|flasher|armband|hi-?vis|helmet light|lantern"),
    ], other="Lights & safety"),
    S("Rucksacks & storage", [
        ("Rucksacks & storage", r"rucksack|backpack|daysack|\bbags?\b|storage|\btrolley\b|holdall"),
    ], other="Rucksacks & storage"),
    S("For dogs", [], path=r"\bdogs?\b", other=""),
    S("Outdoor clothing", [], path=r"clothing|jacket|hoodie|beanie|\bhat\b|\bcap\b|poncho|t-shirt", other=""),
    S("More outdoor gear", [], path=r".", other=""),
]
OUTDOORS_MATCH = ["For dogs", "Paddleboards & watersports", "Campervan & caravan", "Tents & awnings", "Sleeping bags",
                  "Lights & safety", "Camping furniture", "Camping kitchen", "Rucksacks & storage", "Outdoor clothing",
                  "More outdoor gear"]

CYCLING = [
    S("Road bikes", [("Road bikes", r"ultra-race|ultra-road|ultra road|ultra-aero|ultra aero|ultra tri|endurance|"
                                    r"allroad|r872|road bike")], other="Road bikes"),
    S("Gravel & off-road bikes", [("Gravel & off-road bikes", r"gravel|ultra-grit|allgrit|\bht\b|mountain|\btrail\b|"
                                                              r"adventure")], other="Gravel & off-road bikes"),
    S("Mixed terrain & commuting", [("Mixed terrain & commuting", r"\bcgr\b|hybrid|urban|commuter|\bcity\b")],
      other="Mixed terrain & commuting"),
    S("Accessories", [
        ("Mudguards & pannier racks", r"mudguard|eyelet|pannier"),
        ("Bottles & cages", r"bottle|\bcages?\b"),
        ("Tools, touch-up paint & storage", r"\bpaint\b|\btools?\b|tool kit|storage|frame wrap|\bpump\b"),
        ("Computer mounts", r"computer mount|out-front|garmin|wahoo"),
        ("Lights", r"\blights?\b"),
    ], path=r".", other="More accessories"),
    S("Spare parts", [
        ("Derailleur hangers", r"hanger"),
        ("Thru axles", r"thru.?axle|axle lever|\baxle\b"),
        ("Headsets & stackers", r"headset|stacker|top cap"),
        ("Seatposts & clamps", r"seatpost|seat clamp|saddle clamp|seatpost wedge|seat tube|\bwedge\b|\bclamp\b"),
        ("Handlebar fittings", r"\bbar\b|handlebar|\bstem\b|bolt kit|faceplate|extension kit|lever fit"),
        ("Frame covers & cable guides", r"\bcover\b|\bbung\b|cable guide|mudguard bridge"),
        ("Frames", r"^ribble (allroad ti|ultra-aero sl) \||frameset|\bframe\b(?!.*(storage|door|wrap))"),
    ]),
]
# Parts and accessories are named after the bike they fit, so they are tried first.
CYCLING_MATCH = ["Spare parts", "Accessories", "Road bikes", "Gravel & off-road bikes", "Mixed terrain & commuting"]
CYCLING_DISPLAY = ["Road bikes", "Gravel & off-road bikes", "Mixed terrain & commuting", "Accessories", "Spare parts"]
CYCLING_TAGS = [("Electric", r"\|[^|]*(\be\b|electric|e-bike)", "full", ["Road bikes", "Gravel & off-road bikes", "Mixed terrain & commuting"]),
                ("Ex-demo & clearance", r"^outlet\b|ex-demo|clearance", "full", None)]
